#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + emulator verification of the v1.0.18 8-LOOK engine build."""
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble  # noqa: E402
from calibrate_look_records import calibrated  # noqa: E402

IB = 0x60021020
CAVE = 0x12C58A4
CAVE_VA = IB + CAVE
FW = ROOT / "firmware" / "E125_v1.0.18_LUT8_ENGINE.BIN"
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
PORT = 18918
FAILS = []


def check(cond, msg):
    if cond:
        print(f"  OK  {msg}")
    else:
        FAILS.append(msg)
        print(f"  FAIL {msg}")


def static():
    raw = open(FW, "rb").read()
    b0 = parse_blocks(raw)[0]
    d = descramble(b0["body"]) if b0["flags"] else b0["body"]
    lut = list(d[CAVE + 0x8C:CAVE + 0x94])
    check(lut == [1, 2, 3, 5, 0, 4, 6, 7], f"8-way LUT = {lut}")
    ptr = struct.unpack_from("<I", d, CAVE + 0x83)[0]
    check(ptr == CAVE_VA + 0x300, f"helper table ptr = {ptr:#x}")
    names = d[CAVE + 0x240:CAVE + 0x240 + 21]
    check(names == b"Velvia\x00Kodachrome64\x00\xff", f"names = {names!r}")
    tbl = d[CAVE + 0x300:CAVE + 0x300 + 0x1E0]
    # first 6 records must be byte-identical to v1.0.15's originals
    base_raw = open(ROOT / "firmware" / "E125_v1.0.15_STAGE13_LOOK.BIN", "rb").read()
    b0b = parse_blocks(base_raw)[0]
    db = descramble(b0b["body"]) if b0b["flags"] else b0b["body"]
    check(tbl[:0x168] == db[CAVE + 0x94:CAVE + 0x94 + 0x168],
          "records 0..5 byte-identical to v1.0.15")
    r6 = struct.unpack_from("<24h", tbl, 6 * 0x3C)
    r7 = struct.unpack_from("<24h", tbl, 7 * 0x3C)
    check(r6 == calibrated("Velvia"), "record 6 = calibrated Velvia")
    check(r7 == calibrated("Kodachrome64"), "record 7 = calibrated Kodachrome64")
    check(all(b == 0xFF for b in tbl[6 * 0x3C + 48:7 * 0x3C]) and
          all(b == 0xFF for b in tbl[7 * 0x3C + 48:8 * 0x3C]),
          "record 6/7 trailing 12B stay 0xFF")
    # Stage13 nameptr still points into the untouched 6-name area
    for k, delta in enumerate((0, 6, 0x11, 0x1D, 0x24, 0x2D)):
        np = struct.unpack_from("<I", d, 0x126B4F8 + 12 * k + 4)[0]
        check(np == CAVE_VA + 0x200 + delta, f"descr nameptr {k} unchanged")
    return d


def api(base, obj, token, timeout=120):
    h = {"Content-Type": "application/json", "x-token": token}
    req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(), headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def emulator():
    if not (EMU / "bin" / "play.mjs").exists():
        print("  SKIP emulator: EMU_ROOT not set / om-emu not present")
        return
    out = ROOT / "_verify" / "play_lut8"
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(out)]
    proc = subprocess.Popen(args, cwd=str(EMU), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    token = None
    t0 = time.time()
    while time.time() - t0 < 300:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            continue
        sys.stderr.write("[emu] " + line)
        m = re.search(r"http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)", line)
        if m:
            token = m.group(2)
            break
    if not token:
        FAILS.append("emulator did not start")
        print("  FAIL emulator did not start")
        return
    base = f"http://127.0.0.1:{PORT}"
    try:
        for _ in range(40):
            st = api(base, {"op": "state"}, token, timeout=60)
            if st.get("state") == "running":
                break
            time.sleep(1)
        check(st.get("state") == "running", f"emulator state = {st.get('state')}")
        stats = api(base, {"op": "stats"}, token, timeout=60)
        s = stats.get("stats", stats)
        faults = s.get("faults", s.get("fault", 0))
        instr = s.get("insns", s.get("instructions", 0))
        print(f"  stats: instructions={instr} faults={faults}")
        check(not faults, "no emulator faults")
        for nm, addr, size, want in (
            ("LUT", CAVE_VA + 0x8C, 8, bytes([1, 2, 3, 5, 0, 4, 6, 7])),
            ("table ptr", CAVE_VA + 0x83, 4, struct.pack("<I", CAVE_VA + 0x300)),
            ("names", CAVE_VA + 0x240, 21, b"Velvia\x00Kodachrome64\x00\xff"),
        ):
            r = api(base, {"op": "read", "addr": addr, "size": size}, token, timeout=60)
            live = bytes.fromhex(r.get("hex", ""))
            check(live == want, f"live RAM {nm}: {live.hex()}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def main():
    print("=" * 70)
    print("1. static verification")
    print("=" * 70)
    static()
    print()
    print("=" * 70)
    print("2. emulator boot + live RAM")
    print("=" * 70)
    emulator()
    print()
    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  - " + f)
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
