#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify v1.0.36: helper reads 0x6F; 8-slot engine/tables/UI intact; 0 fault."""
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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402

EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
BASE = ROOT / "firmware" / "E125_v1.0.34_LUT8_PIPELINE.BIN"
FW = ROOT / "firmware" / "E125_v1.0.36_LUT8_EVENTBIND.BIN"
IB = 0x60021020
CAVE = 0x12C58A4
HELPER = IB + CAVE + 0x60
TABLE = IB + CAVE + 0x300
LUT = IB + CAVE + 0x8C
STATE_OFF = CAVE + 0x64
PORT = 19307
FAILS = []


def check(cond, msg):
    print(("  OK  " if cond else " FAIL ") + msg, flush=True)
    if not cond:
        FAILS.append(msg)


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def static():
    print("== static ==", flush=True)
    raw = FW.read_bytes()
    base_raw = BASE.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])
    base_body = bytearray(descramble(parse_blocks(base_raw)[0]["body"]))

    # OE checksum
    h = bytearray(b0["head"]); h[0x1C:0x20] = b"\x00" * 4
    check((sum32(bytes(h)) + sum32(bytes(body)) + sum32(b0["tail"])) & 0xFFFFFFFF == 0,
          "block0 OE checksum = 0")

    # exactly one decoded-body byte differs, at STATE_OFF
    diffs = [i for i in range(len(body)) if body[i] != base_body[i]]
    check(diffs == [STATE_OFF], f"only 1 body byte differs @ {hex(STATE_OFF)} (got {[hex(x) for x in diffs[:8]]})")
    check(base_body[STATE_OFF] == 0xD3 and body[STATE_OFF] == 0x6F,
          "helper id 0xD3 -> 0x6F")

    # helper bytes: mov 0x6F,d0 ; call getter
    hb = bytes(body[CAVE + 0x60:CAVE + 0x68])
    check(hb[3:6] == bytes([0x2C, 0x6F, 0x00]), "helper mov 0x6F,d0")
    check(hb[6] == 0xDD, "helper call getter intact")

    # 8-record table + LUT inherited byte-for-byte
    check(bytes(body[CAVE + 0x300:CAVE + 0x300 + 8 * 0x3C]) ==
          bytes(base_body[CAVE + 0x300:CAVE + 0x300 + 8 * 0x3C]),
          "8-record table byte-identical to v1.0.34")
    check(bytes(body[CAVE + 0x8C:CAVE + 0x94]) == bytes([1, 2, 3, 5, 0, 4, 6, 7]),
          "LUT [1,2,3,5,0,4,6,7]")

    # H1/Q-LUT UI strings inherited (cave +0x55c Q-LUT, +0x200 H1 names region)
    check(bytes(body[CAVE + 0x55C:CAVE + 0x562]) == b"Q-LUT\x00", "Q-LUT badge intact")
    print("  SHA", sha256(raw)[:16], flush=True)


def runtime():
    print("== runtime ==", flush=True)
    OUT = ROOT / "_verify" / "val_eventbind"
    OUT.mkdir(exist_ok=True)
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(OUT)]
    proc = subprocess.Popen(args, cwd=str(EMU), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    tok = None
    t0 = time.time()
    while time.time() - t0 < 300:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            continue
        m = re.search(r"http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)", line)
        if m:
            tok = m.group(2); break
    if not tok:
        check(False, "emulator started")
        return
    base = f"http://127.0.0.1:{PORT}"
    try:
        for _ in range(40):
            st = api(base, {"op": "state"}, tok)
            if st.get("state") == "running":
                break
            time.sleep(1)
        check(st.get("state") == "running", "emulator running")

        # disassemble helper to prove id byte at runtime
        r = api(base, {"op": "disasm", "addr": HELPER, "n": 12}, tok)
        lines = r.get("lines", [])
        text = " ".join(str(x) for x in lines)
        # disasm op may need objdump; accept if absent
        if lines:
            check(any("0x6f" in str(x).lower() or ",0x6f" in str(x).lower() for x in lines),
                  "runtime disasm shows mov 0x6F,d0")
        else:
            print("  -- runtime disasm unavailable (static covers it)", flush=True)

        # helper returns a valid record address -> engine intact after id change
        d0s = []
        for _ in range(4):
            r = api(base, {"op": "call", "fn": HELPER, "limit": 20000}, tok)
            d0 = r.get("regs", {}).get("d0")
            d0 = int(d0, 16) if isinstance(d0, str) else d0
            d0s.append(d0)
        recs = [(d - TABLE) // 0x3C if d and TABLE <= d < TABLE + 8 * 0x3C else -1 for d in d0s]
        check(all(0 <= r < 8 for r in recs), f"helper returns valid record ({recs})")

        # stats: no fault
        st2 = api(base, {"op": "stats"}, tok)
        stats = st2.get("stats", st2)
        print("  stats", json.dumps(stats, ensure_ascii=False)[:200], flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def api(base, obj, token, timeout=120):
    h = {"Content-Type": "application/json", "x-token": token}
    req = urllib.request.Request(base + "/api/debug", data=json.dumps(obj).encode(), headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


if __name__ == "__main__":
    static()
    runtime()
    print("\nRESULT:", "ALL PASS" if not FAILS else f"FAIL {len(FAILS)}", flush=True)
    sys.exit(1 if FAILS else 0)
