#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Locate property 0xD3's descriptor and allowed-value table in E125.

The firmware's own descriptor lookup (0x503DA999 in om-emu's lab model)
returns a pointer to an 18-byte record:

    u16 sid, u16 key, u32 allowed_ptr, u32 values_ptr,
    u16 nbytes, u16 elem, u8, u8 dtype

elem==1 means allowed_ptr holds a byte array of nbytes entries; elem==2 is
u16.  Extending the allowed list with 6/7 is what a true UI slot 7/8 needs.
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
FW = ROOT / "firmware" / "E125_v1.0.19_LUT8_REMAP.BIN"
DESC_LOOKUP = 0x503DA999
PORT = 18921


def api(base, obj, token, timeout=120):
    h = {"Content-Type": "application/json", "x-token": token}
    req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(), headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def main():
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(ROOT / "_verify" / "probe_desc")]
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

        # brute-force the call-site frame for DESC_LOOKUP
        frame = None
        for cand in ([0xF0, 0x08], [0xF0, 0x0C], [0xF0, 0x10], [0xF0, 0x14],
                     [0xF0, 0x18], [0xE0, 0x10], [0x00, 0x08], [0x0F, 0x10],
                     [0xFF, 0x10], [0xF0, 0x20]):
            r = api(base, {"op": "call", "fn": DESC_LOOKUP, "frame": cand,
                           "regs": {"d0": 0xD3}, "limit": 20000}, token, timeout=60)
            if "error" not in r:
                frame = cand
                print(f"DESC_LOOKUP frame accepted: {cand}")
                break
        if frame is None:
            print("DESC_LOOKUP: no frame accepted; cannot read descriptor")
            return 0
        for sid in (0xD3,):
            r = api(base, {"op": "call", "fn": DESC_LOOKUP, "frame": frame,
                           "regs": {"d0": sid}, "limit": 20000}, token, timeout=60)
            if "error" in r:
                print(f"DESC_LOOKUP({sid:#x}) ERROR:", r["error"])
                continue
            a = int(r["regs"]["a0"], 16) if isinstance(r["regs"]["a0"], str) else r["regs"]["a0"]
            print(f"\nDESC_LOOKUP(0x{sid:X}) -> {a:#x}")
            if not a:
                continue
            d = api(base, {"op": "read", "addr": a, "size": 18}, token, timeout=60)
            raw = bytes.fromhex(d["hex"])
            sid_, key, allowed, values, nbytes, elem, b6, dtype = struct.unpack("<HHIIHHBB", raw)
            print(f"  sid={sid_:#x} key={key:#x} allowed={allowed:#x} values={values:#x} "
                  f"nbytes={nbytes} elem={elem} b6={b6} dtype={dtype}")
            if nbytes and allowed:
                a2 = api(base, {"op": "read", "addr": allowed, "size": nbytes}, token, timeout=60)
                blob = bytes.fromhex(a2["hex"])
                if elem == 1:
                    vals = list(blob)
                elif elem == 2:
                    vals = list(struct.unpack(f"<{nbytes // 2}H", blob))
                else:
                    vals = blob.hex()
                print(f"  allowed[{nbytes}B, elem={elem}] = {vals}")
            if values:
                v = api(base, {"op": "read", "addr": values, "size": 32}, token, timeout=60)
                print(f"  values@ {values:#x}: {v['hex']}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
