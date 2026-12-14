#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + emulator verification of the v1.0.19 LUT-remap firmware."""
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

IB = 0x60021020
CAVE = 0x12C58A4
CAVE_VA = IB + CAVE
TABLE_VA = CAVE_VA + 0x300
LUT_VA = CAVE_VA + 0x8C
HELPER = CAVE_VA + 0x60
TABLES = (0x126B4F8, 0x126E518, 0x1278FB0, 0x127C048)
FW = ROOT / "firmware" / "E125_v1.0.19_LUT8_REMAP.BIN"
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
PORT = 18920
FAILS = []


def check(cond, msg):
    print(f"  {'OK  ' if cond else 'FAIL'} {msg}")
    if not cond:
        FAILS.append(msg)


def body(path):
    b0 = parse_blocks(open(path, "rb").read())[0]
    return descramble(b0["body"]) if b0["flags"] else b0["body"]


def api(base, obj, token, timeout=120):
    h = {"Content-Type": "application/json", "x-token": token}
    req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(), headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def static():
    d = body(FW)
    base = body(ROOT / "firmware" / "E125_v1.0.18_LUT8_ENGINE.BIN")
    check(list(d[CAVE + 0x8C:CAVE + 0x94]) == [1, 2, 3, 7, 0, 6, 6, 7],
          "LUT = [1,2,3,7,0,6,6,7]")
    # record table unchanged from v1.0.18 (incl. calibrated 6/7)
    check(d[CAVE + 0x300:CAVE + 0x300 + 0x1E0] ==
          base[CAVE + 0x300:CAVE + 0x300 + 0x1E0],
          "8-record table identical to v1.0.18")
    # nameptrs: slot3 -> Velvia, slot4 -> Kodachrome64, others unchanged
    for t in TABLES:
        for k in range(6):
            np = struct.unpack_from("<I", d, t + 12 * k + 4)[0]
            old_np = struct.unpack_from("<I", base, t + 12 * k + 4)[0]
            if k == 3:
                check(np == CAVE_VA + 0x240,
                      f"table {t:#x} slot3 nameptr -> Velvia")
                check(np != old_np, f"table {t:#x} slot3 nameptr changed")
            elif k == 4:
                check(np == CAVE_VA + 0x247,
                      f"table {t:#x} slot4 nameptr -> Kodachrome64")
                check(np != old_np, f"table {t:#x} slot4 nameptr changed")
            else:
                check(np == old_np, f"table {t:#x} slot{k} nameptr unchanged")
    # Only the low two bytes of each nameptr change (0x6128xxxx -> 0x612e6xxx
    # keeps the high half), plus LUT index 3 (5->7) and index 5 (4->6).
    diffs = [i for i in range(len(d)) if d[i] != base[i]]
    expected = {CAVE + 0x8C + 3, CAVE + 0x8C + 5}
    for t in TABLES:
        for k in (3, 4):
            expected.update(range(t + 12 * k + 4, t + 12 * k + 6))
    check(set(diffs) == expected,
          f"exactly {len(expected)} bytes differ from v1.0.18 (got {len(diffs)})")


def emulator():
    if not (EMU / "bin" / "play.mjs").exists():
        print("  SKIP emulator: EMU_ROOT not set / om-emu not present")
        return
    out = ROOT / "_verify" / "play_lut8_remap"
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
        check(False, "emulator did not start")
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
        print(f"  stats: insns={s.get('insns')} faults={s.get('faults')}")
        check(not s.get("faults"), "no emulator faults")

        for nm, addr, size, want in (
            ("LUT", LUT_VA, 8, bytes([1, 2, 3, 7, 0, 6, 6, 7])),
            ("names", CAVE_VA + 0x240, 20, b"Velvia\x00Kodachrome64\x00"),
            ("slot3 nameptr", IB + TABLES[0] + 12 * 3 + 4, 4,
             struct.pack("<I", CAVE_VA + 0x240)),
            ("slot4 nameptr", IB + TABLES[0] + 12 * 4 + 4, 4,
             struct.pack("<I", CAVE_VA + 0x247)),
        ):
            r = api(base, {"op": "read", "addr": addr, "size": size}, token, timeout=60)
            live = bytes.fromhex(r.get("hex", ""))
            check(live == want, f"live RAM {nm}: {live.hex()}")

        # Decisive proof: property 0xD3 currently reads 1, so helper consumes
        # LUT[1].  Rewrite LUT[1] to the two record ids that modes 3/5 now map
        # to; if helper lands on 7/6, those records are genuinely consumed.
        print("  helper reachability via live-RAM LUT[1] retarget:")
        for want_rec in (7, 6):
            api(base, {"op": "write", "addr": LUT_VA,
                       "hex": bytes([1, want_rec, 3, 7, 0, 6, 6, 7]).hex()},
                token, timeout=60)
            h = api(base, {"op": "call", "fn": HELPER, "limit": 20000}, token, timeout=60)
            d0 = h.get("regs", {}).get("d0")
            d0 = int(d0, 16) if isinstance(d0, str) else d0
            rec = (d0 - TABLE_VA) // 0x3C if d0 and TABLE_VA <= d0 < TABLE_VA + 8 * 0x3C else -1
            check(rec == want_rec, f"helper -> record {rec} (want {want_rec})")
        api(base, {"op": "write", "addr": LUT_VA,
                   "hex": bytes([1, 2, 3, 7, 0, 6, 6, 7]).hex()}, token, timeout=60)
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
    print("2. emulator boot + live RAM + reachability")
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
