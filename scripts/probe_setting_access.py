#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Trace what memory the firmware's setting getter touches for 0xD3.

By arming read probes and then calling `setting {0xD3}`, the hit log reveals
the runtime addresses of the descriptor record and its allowed-value table.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
FW = ROOT / "firmware" / "E125_v1.0.19_LUT8_REMAP.BIN"
PORT = 18922


def api(base, obj, token, timeout=120):
    h = {"Content-Type": "application/json", "x-token": token}
    req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(), headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def main():
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(ROOT / "_verify" / "probe_access")]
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

        # arm read probes over the whole buffer RAM window where the settings
        # store lives (0x60000000..0x61000000), in 1MB chunks
        mem = [{"kind": "r", "addr": 0x60000000 + i * 0x100000, "len": 0x100000}
               for i in range(16)]
        r = api(base, {"op": "probe", "mem": mem}, token, timeout=60)
        if "error" in r:
            print("probe ERROR:", r["error"])
            return 0
        print(f"armed {len(r.get('mem', []))} read probes")

        # read setting 0xD3 -- this runs the firmware's getter
        s = api(base, {"op": "setting", "setting": 0xD3}, token, timeout=60)
        print("setting:", json.dumps(s, ensure_ascii=False)[:300])

        hits = api(base, {"op": "hits", "limit": 2000}, token, timeout=60)
        print(f"hits: {len(hits.get('hits', []))} dropped={hits.get('dropped')}")
        for h in hits.get("hits", [])[:120]:
            print(f"  {h.get('kind')} addr={h.get('addr')} size={h.get('size')} "
                  f"dir={h.get('dir')} val={h.get('value')}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
