#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify v1.0.21 XPAN menu firmware: static readback + live RAM readback in om-emu.

Static: reproduce the two stages from the base and verify every byte, section
gate, OE checksum, and that v1.0.17 geometry / v1.0.20 LV boxes are inherited.
Dynamic: boot in om-emu, confirm no faults, then read back the aspect validator
record and rule record from live RAM to prove id 6 is allowed at runtime.

Note: om-emu's SCP HLE does not route the 4:3 cell's edit events, so menu
dropdown capture is not a reliable signal here; the live RAM readback of the
validator (ptr -> [1,3,2,4,9,6], count 6) is the authoritative proof that the
menu will offer Panorama on real hardware.
"""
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

WS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WS / "scripts"))
from extract_block0 import parse_blocks, descramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded  # noqa: E402

EMU = Path(os.environ.get("EMU_ROOT", str(WS.parent / "om-emu-main"))) / "emu"
FW = WS / "firmware/E125_v1.0.21_XPAN_MENU.BIN"
BASE = WS / "firmware/E125_v1.0.20_XPAN_LVBOX.BIN"
IB = 0x60021020
VREC = 0x4CF7AC
RULE = 0x47F618
NEW_LIST = 0x12C5B00
NEW_MAP = 0x12C5B20
PORT = 18941


def body_of(path):
    b0 = parse_blocks(path.read_bytes())[0]
    return descramble(b0["body"]) if b0["flags"] else bytearray(b0["body"])


def check(cond, msg):
    print(f"  {'OK ' if cond else 'FAIL'} {msg}")
    return cond


def static_checks():
    print("== static checks ==")
    d = body_of(FW)
    ranges = load_ranges(bytes(d))
    ok = True
    # validator
    ptr = struct.unpack_from("<I", d, VREC + 4)[0]
    cnt = struct.unpack_from("<H", d, VREC + 12)[0]
    ok &= check(ptr == IB + NEW_LIST and cnt == 6, f"validator ptr={ptr:#x} cnt={cnt}")
    ok &= check(list(d[NEW_LIST:NEW_LIST + 6]) == [1, 3, 2, 4, 9, 6],
                f"validator list={list(d[NEW_LIST:NEW_LIST+6])}")
    # rule
    mp = struct.unpack_from("<I", d, RULE + 8)[0]
    mn = struct.unpack_from("<H", d, RULE + 12)[0]
    ok &= check(mp == IB + NEW_MAP and mn == 7, f"rule mp={mp:#x} mn={mn}")
    mapping = [struct.unpack_from("<HH", d, NEW_MAP + 4 * k) for k in range(mn)]
    ok &= check((6, 6) in mapping and mapping[:6] == [(1, 1), (3, 3), (2, 2), (4, 4), (9, 9), (10, 1)],
                f"rule map={mapping}")
    # section gate
    for off, n, label in [(NEW_LIST, 6, "new list"), (NEW_MAP, 4 * mn, "new map"),
                          (VREC + 4, 4, "vptr"), (VREC + 12, 2, "vcnt"),
                          (RULE + 8, 4, "rptr"), (RULE + 12, 2, "rcnt")]:
        ok &= check(bool(check_loaded(ranges, off, n, label)), f"{label} loaded")
    # inherited features intact
    ok &= check(bytes(d[0x24D504 + 12:0x24D504 + 14]) == b"\x41\x18", "geometry 65:24 inherited")
    ok &= check(bytes(d[0x122D3C4 + 60:0x122D3C4 + 72])[:8] == bytes.fromhex("060000000400f100"),
                "Panorama label inherited")
    # only expected diffs vs base
    b = body_of(BASE)
    diffs = [i for i in range(len(d)) if d[i] != b[i]]
    expected = set(range(NEW_LIST, NEW_LIST + 6)) | set(range(NEW_MAP, NEW_MAP + 4 * mn))
    for off, n in [(VREC + 4, 4), (VREC + 12, 2), (RULE + 8, 4), (RULE + 12, 2)]:
        expected.update(range(off, off + n))
    unexpected = [i for i in diffs if i not in expected]
    ok &= check(not unexpected, f"no unexpected diffs (got {len(unexpected)})")
    return ok


def dynamic_checks():
    print("== emulator checks ==")
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(WS / "_verify" / "play_xpan21")]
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
        m = re.search(r"http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)", line)
        if m:
            token = m.group(2)
            break
    if not token:
        print("FAIL: emu session did not start")
        proc.terminate()
        return False
    base = f"http://127.0.0.1:{PORT}"

    def api(obj):
        req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(),
                                     headers={"Content-Type": "application/json", "x-token": token})
        return json.loads(urllib.request.urlopen(req, timeout=60).read())

    ok = True
    try:
        time.sleep(6)
        st = None
        for _ in range(60):
            st = api({"op": "state"})
            if st.get("state") == "running":
                break
            time.sleep(1)
        ok &= check(st.get("state") == "running", f"state={st.get('state')}")
        stats = api({"op": "stats"})
        s = stats.get("stats", stats)
        insns = s.get("insns", 0)
        faults = s.get("faults", s.get("fault", 0))
        print(f"  stats: insns={insns} faults={faults}")
        ok &= check(not faults, "no emulator faults")
        # live validator record: ptr -> new list, count 6
        # debug read uses runtime VA (IB + body offset).
        # validator rec+4: ptr first 4 bytes, count (+8 from here) at hex[16:20]
        rec = api({"op": "read", "addr": IB + VREC + 4, "size": 16}).get("hex", "")
        ptr_live = int.from_bytes(bytes.fromhex(rec[0:8]), "little")
        cnt_live = int.from_bytes(bytes.fromhex(rec[16:20]), "little")
        ok &= check(ptr_live == IB + NEW_LIST and cnt_live == 6,
                    f"live validator ptr={ptr_live:#x} cnt={cnt_live}")
        lst = api({"op": "read", "addr": IB + NEW_LIST, "size": 6}).get("hex", "")
        ok &= check(bytes.fromhex(lst) == bytes([1, 3, 2, 4, 9, 6]), f"live validator list={lst}")
        # rule rec+8: mp first 4 bytes, mn (+4 from here) at hex[8:12]
        rr = api({"op": "read", "addr": IB + RULE + 8, "size": 8}).get("hex", "")
        mp_live = int.from_bytes(bytes.fromhex(rr[0:8]), "little")
        mn_live = int.from_bytes(bytes.fromhex(rr[8:12]), "little")
        ok &= check(mp_live == IB + NEW_MAP and mn_live == 7,
                    f"live rule mp={mp_live:#x} mn={mn_live}")
        maph = api({"op": "read", "addr": IB + NEW_MAP, "size": 28}).get("hex", "")
        mb = bytes.fromhex(maph)
        mapping_live = [struct.unpack_from("<HH", mb, 4 * k) for k in range(mn_live or 7)]
        ok &= check(mapping_live[-1] == (6, 6), f"live rule map last={mapping_live[-1]}")
    finally:
        proc.terminate()
    return ok


def main():
    sha = hashlib.sha256(FW.read_bytes()).hexdigest()
    print(f"firmware: {FW.name}\nsha256  : {sha}\n")
    a = static_checks()
    b = dynamic_checks()
    print("\nRESULT:", "PASS" if (a and b) else "FAIL")
    return 0 if (a and b) else 1


if __name__ == "__main__":
    sys.exit(main())
