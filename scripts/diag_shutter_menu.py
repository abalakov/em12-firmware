#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Diagnostic: read back shutter menu hook points and original page from live RAM."""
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
FW = ROOT / "firmware/E125_v1.0.26_SHUTTER_SAFE.BIN"
IB = 0x60021020
PORT = 18991
OUT = ROOT / "_verify/menudiag"
OUT.mkdir(parents=True, exist_ok=True)

# hook points (body offset -> VA)
HOOKS = {
    "information_page": 0x1203CB8,
    "choice_view_registry": 0xEDC7FA,
    "choice_view_count": 0xEDC80E,
    "frame_factory_0_dir": 0xE8F96D,
    "frame_factory_0_cnt": 0xE8F981,
    "scalar_callback_registry": 0xE294D1,
    "action_variant_0": 0x11FEC50,
    "legacy_info_group": 0x1212164,
    "menu_method_cfg_read": 0xADA3E8,
}
MENU_PAYLOAD = IB + 0x23A570
ORIG_INFO_PTR = 0x61FBD094  # original 6-item page pointer in information_page hook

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
if not tok:
    print("NO TOKEN")
    p.terminate()
    sys.exit(1)
time.sleep(10)
base_url = f"http://127.0.0.1:{PORT}"

def api(o):
    req = urllib.request.Request(base_url + "/api/debug", data=json.dumps(o).encode(),
                                 headers={"Content-Type": "application/json", "x-token": tok})
    return json.loads(urllib.request.urlopen(req, timeout=120).read())

print("== live menu hook points ==")
for name, body_off in HOOKS.items():
    va = IB + body_off
    r = api({"op": "read", "addr": va, "size": 8}).get("hex", "")
    print(f"  {name:28} VA {va:#x} : {r}")

print("== payload strings @ menu_payload ==")
r = api({"op": "read", "addr": MENU_PAYLOAD, "size": 0x90}).get("hex", "")
b = bytes.fromhex(r)
print("  first 0x40:", b[:0x40].hex(" "))
print("  ascii @0x10:", repr(b[0x10:0x2c]))

print("== original 6-item page @ 0x61FBD094 ==")
r = api({"op": "read", "addr": ORIG_INFO_PTR, "size": 0x60}).get("hex", "")
b = bytes.fromhex(r)
for i in range(0, len(b), 8):
    print(f"  +{i:#04x}: {b[i:i+8].hex(' ')}")

st = api({"op": "stats"}).get("stats", {})
print("== stats ==", "insns", st.get("insns"), "faults", st.get("faults", st.get("fault")))
p.terminate()
try:
    p.wait(timeout=10)
except Exception:
    p.kill()
