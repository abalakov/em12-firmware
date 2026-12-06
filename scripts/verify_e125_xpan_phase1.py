#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Boot the v1.0.17 XPAN phase-1 firmware in om-emu and read back patched sites."""
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import os  # noqa: E402

WS = Path(__file__).resolve().parent.parent
# om-emu is a separate toolchain and is intentionally not vendored here.
# Point EMU_ROOT at a local checkout (or the post-2026-12-06 archive) to run.
EMU = Path(os.environ.get("EMU_ROOT", str(WS.parent / "om-emu-main"))) / "emu"
FW = WS / "firmware" / "E125_v1.0.17_XPAN65_24_GEOM.BIN"
IB = 0x60021020
PORT = 18917


def api(base, obj, token, timeout=120):
    h = {"Content-Type": "application/json", "x-token": token}
    req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(), headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def main():
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(WS / "_verify" / "play_xpan17")]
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
        print("FAIL: emu session did not start")
        proc.terminate()
        return 1
    base = f"http://127.0.0.1:{PORT}"
    state = None
    t0 = time.time()
    while time.time() - t0 < 180:
        try:
            state = api(base, {"op": "state"}, token, timeout=60)
        except Exception:
            time.sleep(3)
            continue
        if state.get("state") == "running":
            break
        time.sleep(4)
    print("state:", json.dumps(state, ensure_ascii=False)[:800])
    ok = state and state.get("state") == "running"
    stats = api(base, {"op": "stats"}, token, timeout=60)
    print("stats:", json.dumps(stats, ensure_ascii=False)[:800])
    if not ok:
        proc.terminate()
        return 1

    checks = [
        ("ratio id6", IB + 0x24D510, 2, "4118"),
        ("size L", IB + 0x25F554, 4, None),
        ("size M", IB + 0x25F578, 4, None),
        ("label list 1", IB + 0x122D400, 12, None),
        ("label list 2", IB + 0x128A810, 12, None),
        ("Stage13 call", IB + 0x3CB893, 5, "dc11a0ef00"),
        ("Stage13 count", IB + 0x4BC710, 1, "0b"),
    ]
    fails = []
    for name, va, n, want in checks:
        r = api(base, {"op": "read", "addr": va, "size": n}, token, timeout=60)
        h = r.get("hex") or ""
        good = (h.startswith(want) if want else len(h) >= n * 2)
        if not good:
            fails.append(f"{name}: want {want} got {h}")
        print(f"  {'OK ' if good else 'BAD'} {name} VA 0x{va:08X}: {h}")
    fr = api(base, {"op": "frame"}, token, timeout=120)
    print("frame hex len:", len(fr.get("hex") or ""))
    proc.terminate()
    if fails:
        print("FAILURES:")
        for f in fails:
            print(" ", f)
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
