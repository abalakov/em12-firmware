#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify v1.0.22: static table readback + emulator clean run."""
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
from apply_lut_v4 import load_ranges, check_loaded  # noqa: E402

IB = 0x60021020
FW = ROOT / "firmware/E125_v1.0.22_XPAN_CAPTURE.BIN"
BASE = ROOT / "firmware/E125_v1.0.21_XPAN_MENU.BIN"
TABLES = (0x4E9CCE, 0x51AD42, 0x51AF8E)
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"


def sha256(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


def main():
    raw = FW.read_bytes()
    body = descramble(parse_blocks(raw)[0]["body"])
    obody = descramble(parse_blocks(BASE.read_bytes())[0]["body"])
    ranges = load_ranges(body)
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(f"  [{'PASS' if cond else 'FAIL'}] {msg}")
        ok &= bool(cond)

    print("== static ==")
    check(sha256(raw) == "c5bfe658dbd1293fd0999e9c2f2a010c8e4459fdc8341e2ee9dcf081e1c12dcf",
          f"sha256 {sha256(raw)}")
    for base in TABLES:
        w, h, c = struct.unpack_from("<3H", body, base + 30)
        ow, oh, oc = struct.unpack_from("<3H", obody, base + 30)
        check((ow, oh, oc) == {0x4E9CCE: (4544, 3888, 0x607),
                               0x51AD42: (3920, 3360, 0x607),
                               0x51AF8E: (9072, 7776, 0x607)}[base],
              f"base {base:#x} stock row5 {ow}x{oh} code {oc:#x}")
        check(c == 0x1841 and 2.68 < w / h < 2.73,
              f"base {base:#x} new row5 {w}x{h} code {c:#x} ratio {w/h:.4f}")
        check(bool(check_loaded(ranges, base + 30, 6, f"table {base:#x}")),
              f"base {base:#x} row5 loaded")
    diffs = [i for i in range(len(body)) if body[i] != obody[i]]
    expected = set()
    for base in TABLES:
        expected |= set(range(base + 30, base + 36))
    check(set(diffs) == expected, f"diff bytes exactly 3x6 (got {len(diffs)})")
    # container checksum
    blk = parse_blocks(raw)[0]
    ch = bytearray(blk["head"])
    ch[0x1C:0x20] = b"\0" * 4
    n = len(body) - len(body) % 4
    s = sum(memoryview(ch)[:len(ch)-len(ch)%4].cast("I")) & 0xFFFFFFFF
    cb = descramble(blk["body"])
    s += sum(memoryview(cb)[:n].cast("I")) & 0xFFFFFFFF
    s += sum(memoryview(blk["tail"])[:len(blk["tail"])-len(blk["tail"])%4].cast("I")) & 0xFFFFFFFF
    check((s & 0xFFFFFFFF) == 0, "OE checksum")

    print("== emulator ==")
    if not (EMU / "bin/play.mjs").exists():
        print(f"  [SKIP] emulator not found at {EMU}")
        print("RESULT:", "PASS" if ok else "FAIL")
        return
    port = 18950
    out = ROOT / "_verify/capture22"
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
    check(tok is not None, "emulator debug token")
    if tok:
        time.sleep(8)
        base = f"http://127.0.0.1:{port}"

        def api(o):
            req = urllib.request.Request(base + "/api/debug", data=json.dumps(o).encode(),
                                         headers={"Content-Type": "application/json", "x-token": tok})
            return json.loads(urllib.request.urlopen(req, timeout=60).read())

        for cbase in TABLES:
            r = api({"op": "read", "addr": IB + cbase + 30, "size": 6}).get("hex", "")
            w, h, c = struct.unpack_from("<3H", bytes.fromhex(r), 0) if len(r) == 12 else (0, 0, 0)
            check(c == 0x1841 and 2.68 < w / h < 2.73,
                  f"live VA {IB+cbase:#x} row5 {w}x{h} code {c:#x} (hex {r})")
        st = api({"op": "stats"}).get("stats", {})
        insns = st.get("insns", 0)
        faults = st.get("faults", st.get("fault", 0))
        check(insns > 1_000_000, f"emulator ran {insns:,} instructions")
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
