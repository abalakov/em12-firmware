#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + emulator verification for v1.0.34 (8-slot record/.cube pipeline
merged into the H1/Q-LUT UI firmware)."""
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
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

IB = 0x60021020
CAVE = 0x12C58A4
CAVE_VA = IB + CAVE
FW = ROOT / "firmware/E125_v1.0.34_LUT8_PIPELINE.BIN"
BASE = ROOT / "firmware/E125_v1.0.33_LUT8_QLUT.BIN"
PJ = ROOT / "patches/E125_v1.0.34_LUT8_PIPELINE.patch.json"
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
PORT = 19234
OUT = ROOT / "_verify/lut8_pipeline"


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

    # declared patches only
    expected = set()
    for x in pj["patches"]:
        o = int(x["decoded_body_offset"], 16)
        for i, (a, b) in enumerate(zip(bytes.fromhex(x["before"]), bytes.fromhex(x["after"]))):
            if a != b:
                expected.add(o + i)
    diff = set(i for i in range(len(body)) if body[i] != base_body[i])
    check(not (diff - expected), f"no undeclared diffs ({len(diff - expected)})")

    # engine 8-slot
    ptr = struct.unpack_from("<I", body, CAVE + 0x83)[0]
    check(ptr == CAVE_VA + 0x300, f"engine ptr -> +0x300 ({ptr - CAVE_VA:#x})")
    lut = bytes(body[CAVE + 0x8C:CAVE + 0x8C + 8])
    check(lut == bytes([1, 2, 3, 5, 0, 4, 6, 7]), f"8-slot LUT {list(lut)}")

    # record table byte-exact vs v1.0.29
    b29 = descramble(parse_blocks((ROOT / "firmware/E125_v1.0.29_LUT8_MENU.BIN").read_bytes())[0]["body"])
    recs = bytes(body[CAVE + 0x300:CAVE + 0x300 + 0x1E0])
    check(recs == bytes(b29[CAVE + 0x300:CAVE + 0x300 + 0x1E0]),
          "8-record table byte-exact = v1.0.29 (.cube slot8)")

    # 8 names at +0x600, stock six at +0x200 untouched
    names = bytes(body[CAVE + 0x600:CAVE + 0x660]).split(b"\xff")[0]
    got = [x.decode("ascii", errors="ignore") for x in names.split(b"\0") if x]
    want = [s["name"] for s in pj["slots"]]
    check(got == want, f"8 LUT names at +0x600: {got}")
    check(bytes(body[CAVE + 0x200:CAVE + 0x206]) == b"Astia\0",
          "stock 6 names at +0x200 preserved")

    # H1 / Q-LUT UI retained
    k, sid, ptr, val = struct.unpack_from("<HHII", body, 0x122CF00 + 11 * 12)
    check((k, sid) == (1, 0x1B) and ptr == CAVE_VA + 0x500, "H1 Custom LUT row retained")
    for off, want_code in [(0x128C264, 0x05A0), (0x128C390, 0x05A0), (0x128C5C4, 0x05A0)]:
        k, sid, ptr, val = struct.unpack_from("<HHII", body, off)
        check((k, val) == (1, want_code), f"Q-LUT row @{off:#x} retained")

    # section gate / overlap
    spans = [(int(x["decoded_body_offset"], 16), len(bytes.fromhex(x["after"])), x["label"])
             for x in pj["patches"]]
    for off, n, label in spans:
        check(bool(check_loaded(load_ranges(bytes(body)), off, n, label)),
              f"{label} in loaded range")
    check_no_overlap(spans)
    check(True, "no patch overlap")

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

        check(read(CAVE_VA + 0x83, 4) == struct.pack("<I", CAVE_VA + 0x300),
              "live engine ptr = +0x300")
        check(read(CAVE_VA + 0x8C, 8) == bytes([1, 2, 3, 5, 0, 4, 6, 7]),
              "live 8-slot LUT")
        check(read(CAVE_VA + 0x300, 0x1E0) == recs, "live 8-record table byte-exact")
        got = read(CAVE_VA + 0x600, 0x60).split(b"\xff")[0]
        live_names = [x.decode("ascii", errors="ignore") for x in got.split(b"\0") if x]
        check(live_names == want, f"live 8 LUT names: {live_names}")
        check(read(CAVE_VA + 0x500, 11) == b"Custom LUT\0", "live H1 string")
        check(read(CAVE_VA + 0x55C, 6) == b"Q-LUT\0", "live Q-LUT badge")

        # prove the 8-slot engine actually consumes record 6/7: rewrite LUT[1]
        # in live RAM, call helper, read back returned record-table address.
        TABLE = CAVE_VA + 0x300
        LUT = CAVE_VA + 0x8C
        orig = bytes([1, 2, 3, 5, 0, 4, 6, 7])
        for rec in (1, 6, 7):
            api({"op": "write", "addr": LUT,
                 "hex": bytes([1, rec, 3, 5, 0, 4, 6, 7]).hex()})
            h = api({"op": "call", "fn": CAVE_VA + 0x60, "limit": 20000})
            d0 = h.get("regs", {}).get("d0")
            d0 = int(d0, 16) if isinstance(d0, str) else d0
            idx = (d0 - TABLE) // 0x3C if d0 and TABLE <= d0 < TABLE + 8 * 0x3C else -1
            check(idx == rec, f"helper LUT[1]={rec} -> record {idx}")
        api({"op": "write", "addr": LUT, "hex": orig.hex()})

        st = api({"op": "stats"}).get("stats", {})
        insns = st.get("insns", 0)
        faults = st.get("faults", st.get("fault", 0))
        print(f"  insns={insns} faults={faults}")
        check(not faults, "no emulator faults")
        check(insns > 50_000_000, "sufficient emulator run")
    p.terminate()
    try:
        p.wait(timeout=10)
    except Exception:
        p.kill()
    print("RESULT:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
