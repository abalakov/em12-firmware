#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + emulator verification for v1.0.27 default-ON shutter build."""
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

IB = 0x60021020
FW = ROOT / "firmware/E125_v1.0.27_SHUTTER_AUTO.BIN"
BASE = ROOT / "firmware/E125_v1.0.26_SHUTTER_SAFE.BIN"
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
PORT = 18993
OUT = ROOT / "_verify/shutter27"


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
    pj = json.loads((ROOT / "patches/E125_v1.0.27_SHUTTER_AUTO.patch.json").read_text())
    check(sha256(raw) == pj["output"]["sha256"], f"SHA matches patch json: {sha256(raw)[:16]}")
    blk = parse_blocks(raw)[0]
    h = bytearray(blk["head"]); h[0x1C:0x20] = b"\0" * 4
    check((sum32(bytes(h)) + sum32(body) + sum32(blk["tail"])) & 0xFFFFFFFF == 0,
          "block0 OE checksum")

    diff = set(i for i in range(len(body)) if body[i] != base_body[i])
    expected = set()
    for x in pj["patches"]:
        off = int(x["decoded_body_offset"], 16)
        a = bytes.fromhex(x["after"]); b = bytes.fromhex(x["before"])
        for i in range(len(a)):
            if a[i] != b[i]:
                expected.add(off + i)
    check(diff == expected, f"diff exactly declared patches ({len(diff)} bytes)")

    check(struct.unpack_from("<I", body, 0x239650)[0] == 1, "config valid flag = 1")
    check(struct.unpack_from("<I", body, 0x239654)[0] == 2, "sound key 0x401 = 2")
    check(struct.unpack_from("<I", body, 0x239658)[0] == 3, "volume key 0x33e = 3")
    check(body[0x236F8C] == 0xCA, "play gate 0x2fa: beq -> bra")
    # WAV payload still intact from v1.0.26
    wav = Path("F:/User/OM-EM12/em12-firmware/_verify/tmp/shutter/a7_shutter_clean.wav").read_bytes()
    check(body[0x23BBE0:0x23BBE0 + len(wav)] == wav, "WAV payload byte-exact")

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
        base_url = f"http://127.0.0.1:{PORT}"
        def api(o):
            req = urllib.request.Request(base_url + "/api/debug", data=json.dumps(o).encode(),
                                         headers={"Content-Type": "application/json", "x-token": tok})
            return json.loads(urllib.request.urlopen(req, timeout=120).read())

        r = api({"op": "read", "addr": IB + 0x239650, "size": 12}).get("hex", "")
        check(r == "010000000200000003000000", f"live config cache: {r}")
        r = api({"op": "read", "addr": IB + 0x236F8C, "size": 2}).get("hex", "")
        check(r.startswith("ca"), f"live play gate bra: {r}")
        r = api({"op": "read", "addr": IB + 0x23BBE0, "size": 44}).get("hex", "")
        check(r == wav[:44].hex(), f"live WAV RIFF header: {r[:32]}")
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
