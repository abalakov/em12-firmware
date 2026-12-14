#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + emulator verification for v1.0.29 eight-LUT menu build."""
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble  # noqa: E402
from apply_lut_v4 import load_ranges  # noqa: E402

IB = 0x60021020
CAVE = 0x12C58A4
TABLES = (0x126B4F8, 0x126E518, 0x1278FB0, 0x127C048)
FW = ROOT / "firmware/E125_v1.0.29_LUT8_MENU.BIN"
BASE = ROOT / "firmware/E125_v1.0.18_LUT8_ENGINE.BIN"
PJ = ROOT / "patches/E125_v1.0.29_LUT8_MENU.patch.json"
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
PORT = 18997
OUT = ROOT / "_verify/lut8_menu"


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def main():
    ok = True

    def check(c, m):
        nonlocal ok
        print(f"  [{'PASS' if c else 'FAIL'}] {m}")
        ok &= bool(c)

    raw = FW.read_bytes()
    base = BASE.read_bytes()
    body = descramble(parse_blocks(raw)[0]["body"])
    base_body = descramble(parse_blocks(base)[0]["body"])
    pj = json.loads(PJ.read_text(encoding="utf-8"))

    print("== static ==")
    check(sha256(raw) == pj["output"]["sha256"], f"SHA = {sha256(raw)[:16]}")
    blk = parse_blocks(raw)[0]
    h = bytearray(blk["head"]); h[0x1C:0x20] = b"\0" * 4
    check((sum32(bytes(h)) + sum32(body) + sum32(blk["tail"])) & 0xFFFFFFFF == 0,
          "block0 OE checksum")
    r = load_ranges(bytes(body))
    for off, n, lbl in [(CAVE + 0x200, 0x60, "names"), (CAVE + 0x300, 0x1E0, "records")]:
        check(bool(any(a <= off and off + n <= z for _, a, z in r)), f"{lbl} loaded")
    expected = set()
    for x in pj["patches"]:
        o = int(x["decoded_body_offset"], 16)
        for i, (a, b) in enumerate(zip(bytes.fromhex(x["before"]), bytes.fromhex(x["after"]))):
            if a != b:
                expected.add(o + i)
    diff = set(i for i in range(len(body)) if body[i] != base_body[i])
    check(not (diff - expected), f"no undeclared diffs ({len(diff - expected)})")
    for t in TABLES:
        entries = []
        for k in range(8):
            kind, sid = struct.unpack_from("<HH", body, t + k * 12)
            ptr = struct.unpack_from("<I", body, t + k * 12 + 4)[0]
            val = struct.unpack_from("<i", body, t + k * 12 + 8)[0]
            entries.append((kind, sid, ptr, val))
        check(all(e[0] == 1 and e[1] == 0x1B and
                  IB + CAVE + 0x200 <= e[2] < IB + CAVE + 0x300 for e in entries),
              f"table {t:#x}: 8 LUT descriptors")
        check(entries[6][3] == 6 and entries[7][3] == 7,
              f"table {t:#x}: slot values 6/7")

    print("== emulator ==")
    if not (EMU / "bin/play.mjs").exists():
        print(f"  [SKIP] no emulator at {EMU}")
        print("RESULT:", "PASS" if ok else "FAIL")
        sys.exit(0 if ok else 1)
    OUT.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(
        ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off", "--no-browser",
         "--debug-api", "--port", str(PORT), "--main", str(FW), "--out", str(OUT)],
        cwd=str(EMU), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1)
    tok = None
    t0 = time.time()
    while time.time() - t0 < 180:
        line = p.stdout.readline()
        if line:
            m = re.search(r"http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)", line)
            if m:
                tok = m.group(2)
                break
    check(tok is not None, "debug token")
    if tok:
        time.sleep(10)
        url = f"http://127.0.0.1:{PORT}"

        def api(o):
            req = urllib.request.Request(url + "/api/debug", data=json.dumps(o).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "x-token": tok})
            return json.loads(urllib.request.urlopen(req, timeout=120).read())

        def read(addr, size):
            return bytes.fromhex(api({"op": "read", "addr": addr, "size": size}).get("hex", ""))

        names = read(IB + CAVE + 0x200, 0x60)
        got = [x.decode("ascii", errors="ignore") for x in names.split(b"\0")
               if x and all(32 <= c < 127 for c in x)]
        want = [s["name"] for s in pj["slots"]]
        check(got == want, f"live names: {got}")
        rec0 = read(IB + CAVE + 0x300, 0x1E0)
        check(rec0 == bytes(body[CAVE + 0x300:CAVE + 0x300 + 0x1E0]),
              "live 8-record table byte-exact")
        for t in TABLES:
            b = read(IB + t, 8 * 12)
            check(b == bytes(body[t:t + 8 * 12]), f"live descriptors {t:#x}")
        st = api({"op": "stats"}).get("stats", {})
        faults = st.get("faults", st.get("fault", 0))
        print(f"  insns={st.get('insns')} faults={faults}")
        check(not faults, "no emulator faults")
    p.terminate()
    try:
        p.wait(timeout=10)
    except Exception:
        p.kill()
    print("RESULT:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
