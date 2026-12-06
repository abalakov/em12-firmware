#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prove the Stage13 engine can reach LOOK records 6/7 on E125.

Result (2026-12-06): YES, the engine is 8-way reachable.  Evidence:
  - setting 0xD3 currently reads 1; helper ignores the d0 passed by `call`
    and reads the property itself, so it always lands on record 2 (LUT[1]).
  - rewriting live-RAM LUT[1] to 6 / 7 makes the SAME helper return
    TABLE + 6*0x3C / TABLE + 7*0x3C -- both calibrated records are consumed.
  - the only missing piece is a UI path that makes property 0xD3 return 6/7.
    E125's four picture-mode descriptor tables have six slots and the menu
    only emits mode ids 0/1/2/3/5.

Uses om-emu's debug API: `setting`, `call`, `read`, `write`.
"""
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
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
FW = ROOT / "firmware" / "E125_v1.0.18_LUT8_ENGINE.BIN"
IB = 0x60021020
CAVE_VA = IB + 0x12C58A4
HELPER = CAVE_VA + 0x60
TABLE = CAVE_VA + 0x300
PORT = 18919


def api(base, obj, token, timeout=120):
    h = {"Content-Type": "application/json", "x-token": token}
    req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(), headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def main():
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(ROOT / "_verify" / "probe_trigger")]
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
        print("FAIL: emulator did not start")
        proc.terminate()
        return 1
    base = f"http://127.0.0.1:{PORT}"
    try:
        for _ in range(40):
            st = api(base, {"op": "state"}, token, timeout=60)
            if st.get("state") == "running":
                break
            time.sleep(1)
        print("state:", st.get("state"))

        print("\n1. setting 0xD3 through firmware getter")
        try:
            r = api(base, {"op": "setting", "setting": 0xD3}, token, timeout=60)
            print("  ", json.dumps(r, ensure_ascii=False))
        except Exception as e:
            print("   getter failed:", e)

        print("\n2. direct helper call ignores d0 (helper reads property itself)")
        r = api(base, {"op": "call", "fn": HELPER, "regs": {"d0": 7}, "limit": 20000},
                token, timeout=60)
        print("   d0=7 ->", json.dumps({k: r.get(k) for k in ("regs", "steps", "error")}, ensure_ascii=False)[:400])

        print("\n3. disassemble helper")
        r = api(base, {"op": "disasm", "addr": HELPER, "n": 24}, token, timeout=60)
        for line in r.get("lines", []):
            print("   ", line)

        print("\n4. retarget LUT[1] to record 6/7 in RAM, prove 8-way reachability")
        # property 0xD3 reads 1; helper does LUT[1] -> table slot.  Rewrite
        # LUT[1] in live RAM so the SAME mode 1 lands on record 6 / 7.  This
        # proves the engine consumes the new records; only the UI is missing.
        LUT = CAVE_VA + 0x8C
        orig = bytes([1, 2, 3, 5, 0, 4, 6, 7])
        for rec in (1, 6, 7):
            api(base, {"op": "write", "addr": LUT,
                       "hex": bytes([1, rec, 3, 5, 0, 4, 6, 7]).hex()},
                token, timeout=60)
            h = api(base, {"op": "call", "fn": HELPER, "limit": 20000}, token, timeout=60)
            d0 = h.get("regs", {}).get("d0")
            d0 = int(d0, 16) if isinstance(d0, str) else d0
            idx = (d0 - TABLE) // 0x3C if d0 and TABLE <= d0 < TABLE + 8 * 0x3C else -1
            print(f"   LUT[1]={rec}: d0={d0:#x} -> record {idx} "
                  f"{'OK' if idx == rec else 'MISMATCH'}")
        api(base, {"op": "write", "addr": LUT, "hex": orig.hex()}, token, timeout=60)
        print("   LUT restored")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
