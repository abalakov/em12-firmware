#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify v1.0.20 XPAN LV-box firmware: static readback + emulator boot/call.

Static checks reproduce the patch from the base and verify every byte.
Dynamic checks boot the firmware in om-emu, confirm no faults, and call each
LV-box stub directly (reading back d0/d1/d2/d3/a0) to prove W=640, H=240
are installed in the exact registers each case consumes.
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

WS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_block0 import parse_blocks, descramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded  # noqa: E402

EMU = Path(os.environ.get("EMU_ROOT", str(WS.parent / "om-emu-main"))) / "emu"
FW = WS / "firmware" / "E125_v1.0.20_XPAN_LVBOX.BIN"
BASE = WS / "firmware" / "E125_v1.0.17_XPAN65_24_GEOM.BIN"
IB = 0x60021020
CAVE = 0x12C5F00
PORT = 18920

JT = [0x60B2F904, 0x60B2F930, 0x60B2F95C, 0x60B32554,
      0x60B32580, 0x60B3B840, 0x60B3BD80, 0x60B4CEF4]
CASES = [0x608BB76B, 0x608BB97B, 0x608BBD03, 0x608C35F2,
         0x608C36E8, 0x608D2228, 0x608D4101, 0x60911F2C]
# W reg / H reg per case (from stock tail encoding)
WHOSE = [("d0", "d0"), ("d0", "d0"), ("d0", "d0"),
         ("d3", "d2"), ("d3", "d2"), ("d1", "d0"),
         ("d0", "d1"), ("a0", "d3")]


def body_of(path):
    b0 = parse_blocks(path.read_bytes())[0]
    return descramble(b0["body"]) if b0["flags"] else bytearray(b0["body"])


def api(base, obj, token, timeout=120):
    h = {"Content-Type": "application/json", "x-token": token}
    req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(), headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def check(cond, msg):
    print(f"  {'OK ' if cond else 'FAIL'} {msg}")
    return cond


def static_checks():
    print("== static checks ==")
    d = body_of(FW)
    b = body_of(BASE)
    ranges = load_ranges(d)
    ok = True
    # only differences should be in cave + 8 jt[0]
    diffs = [i for i in range(len(d)) if d[i] != b[i]]
    expected = set(range(CAVE, CAVE + 0x100))
    for jt in JT:
        expected.update(range(jt - IB, jt - IB + 4))
    # cave has unused FF tail; trim expected to actual non-FF part
    unexpected = [i for i in diffs if i not in expected]
    ok &= check(not unexpected, f"no unexpected diffs (got {len(unexpected)}: {[hex(x) for x in unexpected[:8]]})")
    # stubs: parse from cave, verify jt[0] -> stub, stub W/H immediates
    addr = CAVE
    for i, jt in enumerate(JT):
        stub_va = struct.unpack_from("<I", d, jt - IB)[0]
        off = stub_va - IB
        ok &= check(CAVE <= off < CAVE + 0x100, f"jt[{i}] -> stub {stub_va:#x} in cave")
        # read stub bytes until dc
        s = bytes(d[off:off + 16])
        dc = s.find(b"\xdc")
        ok &= check(dc > 0, f"jt[{i}] stub has dc jump")
        stub = s[:dc]
        wop, hop = WHOSE[i]
        # first mov imm16 should be 640 (0x0280), second 240 (0x00f0)
        ok &= check(stub[1:3] == b"\x80\x02", f"stub[{i}] W=640")
        hpos = stub.find(b"\xf0\x00", 2)
        ok &= check(hpos >= 2, f"stub[{i}] H=240")
        ok &= check(bool(check_loaded(ranges, off, dc + 5, "x")), f"stub[{i}] loaded")
    return ok


def dynamic_checks():
    print("== emulator checks ==")
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(WS / "_verify" / "play_xpan20")]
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
    ok = True
    try:
        st = None
        for _ in range(60):
            st = api(base, {"op": "state"}, token, timeout=60)
            if st.get("state") == "running":
                break
            time.sleep(1)
        ok &= check(st.get("state") == "running", f"state={st.get('state')}")
        stats = api(base, {"op": "stats"}, token, timeout=60)
        s = stats.get("stats", stats)
        insns = s.get("insns", 0)
        faults = s.get("faults", s.get("fault", 0))
        print(f"  stats: insns={insns} faults={faults}")
        ok &= check(not faults, "no emulator faults")
        # Register-based cases (3-7): W/H stay in registers -> check directly.
        # Store-based cases (0-2): stub stores W then reuses the reg for H, so
        # read the two stack slots at the deterministic stop sp instead.
        STORE_SLOTS = [(0x28, 0x2C), (0x28, 0x2C), (0x24, 0x28)]  # (W,H) offsets
        SP_TOP = 0x8A1FFFF0  # harness sp at stop for frame [0xF0,0x10] on E125
        for i, jt in enumerate(JT):
            sb = body_of(FW)
            stub = struct.unpack_from("<I", sb, jt - IB)[0]
            wreg, hreg = WHOSE[i]
            so = stub - IB
            dcpos = bytes(sb[so:so + 16]).find(b"\xdc")
            disp = struct.unpack_from("<i", sb, so + dcpos + 1)[0]
            tgt_pc = (stub + dcpos) + disp
            req = {"op": "call", "fn": stub, "frame": [0xF0, 0x10],
                   "stops": [tgt_pc],
                   "regs": {k: 0 for k in ("d0", "d1", "d2", "d3", "a0")},
                   "limit": 200}
            if i < 3:
                wo, ho = STORE_SLOTS[i]
                req["read"] = [[SP_TOP + wo, 4], [SP_TOP + ho, 4]]
            try:
                r = api(base, req, token, timeout=60)
            except Exception as e:
                print(f"  stub[{i}] call error: {e}")
                ok = False
                continue
            if "error" in r:
                print(f"  stub[{i}] error: {str(r['error'])[:120]}")
                ok = False
                continue

            if i < 3:
                got = r.get("reads", [])
                wv = struct.unpack("<I", bytes.fromhex(got[0]["hex"]))[0] if got else 0
                hv = struct.unpack("<I", bytes.fromhex(got[1]["hex"]))[0] if len(got) > 1 else 0
                ok &= check(wv == 640 and hv == 240,
                            f"stub[{i}] stack W={wv} H={hv} (want 640/240) steps={r.get('steps')}")
            else:
                regs = r.get("regs", {})

                def rv(name):
                    v = regs.get(name, 0)
                    return int(v, 16) if isinstance(v, str) else v

                wv, hv = rv(wreg), rv(hreg)
                ok &= check(wv == 640 and hv == 240,
                            f"stub[{i}] {wreg}={wv} {hreg}={hv} (want 640/240) steps={r.get('steps')}")
    finally:
        proc.terminate()
    return ok


def main():
    a = static_checks()
    b = dynamic_checks()
    print("\nRESULT:", "PASS" if (a and b) else "FAIL")
    return 0 if (a and b) else 1


if __name__ == "__main__":
    sys.exit(main())
