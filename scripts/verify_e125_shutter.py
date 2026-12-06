#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + emulator verification for v1.0.24 electronic-shutter-sound build."""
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
FW = ROOT / "firmware/E125_v1.0.24_ELECTRONIC_SHUTTER.BIN"
BASE = ROOT / "firmware/E125_v1.0.23_XPAN_CAPTURE2.BIN"
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"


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
    base_raw = BASE.read_bytes()
    body = descramble(parse_blocks(raw)[0]["body"])
    base_body = descramble(parse_blocks(base_raw)[0]["body"])
    print("== static ==")
    check(sha256(raw) == "1c249f94ac7fbd39668362f7b835bcc52911fcde3b06425a630fe177d67cbd41",
          f"sha {sha256(raw)}")
    blk = parse_blocks(raw)[0]
    h = bytearray(blk["head"]); h[0x1C:0x20] = b"\0" * 4
    check((sum32(bytes(h)) + sum32(body) + sum32(blk["tail"])) & 0xFFFFFFFF == 0,
          "block0 OE checksum")
    ranges = load_ranges(body)
    sec2 = [r for r in ranges if r[0] == "sec2"][0]
    check(sec2[1] == 0x235FE0 and sec2[2] == 0x55F7E0,
          f"sec2 covers gap: {sec2}")
    # diff against base = loader table + 50 upstream patches
    diff = [i for i in range(len(body)) if body[i] != base_body[i]]
    pj = json.loads((ROOT / "patches/E125_v1.0.24_ELECTRONIC_SHUTTER.patch.json").read_text())
    expected = set()
    for x in pj["patches"]:
        off = int(x["decoded_body_offset"], 16)
        b, a = bytes.fromhex(x["before"]), bytes.fromhex(x["after"])
        expected |= {off + i for i in range(len(a)) if a[i] != b[i]}
    check(set(diff) == expected,
          f"diff bytes exactly the {len(expected)} changed patch bytes (got {len(diff)})")
    check(body[0x236570:0x236570 + 4].hex() == "2c0104dd", "producer code in RAM region")
    check(b"Electronic Shutter Sound" in body[0x23A570:0x23A570 + 0x1668],
          "menu caption payload")
    check(b"Shutter Volume" in body[0x23A570:0x23A570 + 0x1668],
          "volume caption payload")

    print("== emulator ==")
    if not (EMU / "bin/play.mjs").exists():
        print(f"  [SKIP] no emulator at {EMU}")
        print("RESULT:", "PASS" if ok else "FAIL")
        sys.exit(0 if ok else 1)
    port = 18972
    out = ROOT / "_verify/shutter24"
    out.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(
        ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off", "--no-browser",
         "--debug-api", "--port", str(port), "--main", str(FW), "--out", str(out)],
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
        base_url = f"http://127.0.0.1:{port}"
        def api(o):
            req = urllib.request.Request(base_url + "/api/debug", data=json.dumps(o).encode(),
                                         headers={"Content-Type": "application/json", "x-token": tok})
            return json.loads(urllib.request.urlopen(req, timeout=120).read())
        r = api({"op": "read", "addr": IB + 0x236570, "size": 16}).get("hex", "")
        check(r.startswith("2c0104ddfd0d0000"), f"live producer {r}")
        r = api({"op": "read", "addr": IB + 0x23A570, "size": 48}).get("hex", "")
        check(r[:32] == "d61315004808b300e60871177217bd13", f"live menu payload {r}")
        st = api({"op": "stats"}).get("stats", {})
        insns = st.get("insns", 0)
        faults = st.get("faults", st.get("fault", 0))
        check(insns > 1_000_000, f"emulator ran {insns:,} insns")
        check(faults == 0, f"emulator faults {faults}")
    p.terminate()
    try:
        p.wait(timeout=10)
    except Exception:
        p.kill()
    print("RESULT:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
