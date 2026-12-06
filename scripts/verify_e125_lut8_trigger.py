#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + emulator verification for v1.0.35 trigger hook framework.

Proves end-to-end that the Stage13 engine now reads our RAM `state` byte:
  * call reader stub -> d0 == state
  * write state N -> call helper -> returns record N's address
  * call H1 toggle / Q-LUT cycle stub -> state changes as expected
  * stock look behaviour reachable (state=1)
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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

IB = 0x60021020
CAVE = 0x12C58A4
CAVE_VA = IB + CAVE
STATE_VA = CAVE_VA + 0x680
READER = CAVE_VA + 0x6A0
H1TOG = CAVE_VA + 0x6C0
QLUTC = CAVE_VA + 0x6E0
CYCTAB_VA = CAVE_VA + 0x700
HELPER = CAVE_VA + 0x60
TABLE = CAVE_VA + 0x300
FW = ROOT / "firmware/E125_v1.0.35_LUT8_TRIGGER.BIN"
BASE = ROOT / "firmware/E125_v1.0.34_LUT8_PIPELINE.BIN"
PJ = ROOT / "patches/E125_v1.0.35_LUT8_TRIGGER.patch.json"
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
PORT = 19280
OUT = ROOT / "_verify/lut8_trigger"


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def main():
    ok = True

    def check(c, m):
        nonlocal ok
        print(f"  [{'PASS' if c else 'FAIL'}] {m}")
        ok &= bool(c)

    raw = FW.read_bytes()
    base = BASE.read_bytes()
    body = descramble(parse_blocks(raw)[0]["body"])
    base_body = descramble(parse_blocks(base)[0]["body"])
    pj = json.loads(PJ.read_text(encoding="utf-8"))

    print("== static ==")
    check(sha256(raw) == pj["output"]["sha256"], f"SHA = {sha256(raw)[:16]}")
    blk = parse_blocks(raw)[0]
    h = bytearray(blk["head"]); h[0x1C:0x20] = b"\0" * 4
    check((sum32(bytes(h)) + sum32(body) + sum32(blk["tail"])) & 0xFFFFFFFF == 0,
          "block0 OE checksum")
    expected = set()
    for x in pj["patches"]:
        o = int(x["decoded_body_offset"], 16)
        for i, (a, b) in enumerate(zip(bytes.fromhex(x["before"]), bytes.fromhex(x["after"]))):
            if a != b:
                expected.add(o + i)
    diff = set(i for i in range(len(body)) if body[i] != base_body[i])
    check(not (diff - expected), f"no undeclared diffs ({len(diff - expected)})")
    # helper call now targets reader
    disp = struct.unpack_from("<I", body, CAVE + 0x66 + 1)[0]
    check((CAVE_VA + 0x66 + disp) == READER, f"helper call -> reader ({CAVE_VA + 0x66 + disp:#x})")
    check(body[CAVE + 0x680] == 1, "state init = 1")
    check(bytes(body[CAVE + 0x700:CAVE + 0x708]) == bytes([1, 2, 3, 4, 5, 6, 7, 0]),
          "cycle table")
    check(bytes(body[CAVE + 0x708:CAVE + 0x710]) == bytes([1, 0, 1, 1, 1, 1, 1, 1]),
          "toggle table (0<->1)")
    spans = [(int(x["decoded_body_offset"], 16), len(bytes.fromhex(x["after"])), x["label"])
             for x in pj["patches"]]
    for off, n, label in spans:
        check(bool(check_loaded(load_ranges(bytes(body)), off, n, label)),
              f"{label} in loaded range")
    check_no_overlap(spans)
    check(True, "no patch overlap")

    print("== emulator ==")
    OUT.mkdir(parents=True, exist_ok=True)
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
                tok = m.group(2); break
    check(tok is not None, "debug token")
    if tok:
        time.sleep(10)
        baseurl = f"http://127.0.0.1:{PORT}"

        def api(o):
            req = urllib.request.Request(baseurl + "/api/debug", data=json.dumps(o).encode(),
                                         headers={"Content-Type": "application/json", "x-token": tok})
            return json.loads(urllib.request.urlopen(req, timeout=120).read())

        def read(addr, size):
            return bytes.fromhex(api({"op": "read", "addr": addr, "size": size}).get("hex", ""))

        def write(addr, data):
            api({"op": "write", "addr": addr, "hex": data.hex()})

        def call(fn, limit=20000, frame=None):
            # Stubs that only use a0/d0 need no frame (return regs are intact);
            # those that write RAM via a1 need a call-site frame and their
            # bare `ret` may run off afterwards (RAM side effect still applies).
            req = {"op": "call", "fn": fn, "limit": limit}
            if frame:
                req["frame"] = frame
            try:
                return api(req)
            except Exception as e:
                return {"_ranaway": str(e)}

        def d0of(r):
            v = r.get("regs", {}).get("d0")
            return int(v, 16) if isinstance(v, str) else v

        # 1. reader stub returns the state byte
        st = read(STATE_VA, 1)[0]
        r = call(READER)
        check(d0of(r) == st, f"reader stub returns state ({d0of(r)} == {st})")

        # 2. write each state, helper must return LUT[state]'s record address.
        #    LUT = [1,2,3,5,0,4,6,7] (mode -> record index).
        LUT = [1, 2, 3, 5, 0, 4, 6, 7]
        for state in (0, 1, 6, 7):
            write(STATE_VA, bytes([state]))
            h = call(HELPER)
            d0 = d0of(h)
            idx = (d0 - TABLE) // 0x3C if d0 and TABLE <= d0 < TABLE + 8 * 0x3C else -1
            check(idx == LUT[state], f"state={state} -> LUT={LUT[state]} -> helper record {idx}")
        write(STATE_VA, bytes([1]))

        # 3. Q-LUT cycle stub: state=1 -> 2, wrap 7 -> 0
        write(STATE_VA, bytes([1]))
        call(QLUTC, frame=[0xF0, 0x10])
        check(read(STATE_VA, 1)[0] == 2, "Q-LUT cycle: 1 -> 2")
        write(STATE_VA, bytes([7]))
        call(QLUTC, frame=[0xF0, 0x10])
        check(read(STATE_VA, 1)[0] == 0, "Q-LUT cycle: 7 -> 0 (wrap)")

        # 4. H1 toggle stub: state=1 -> 0, state=0 -> 1
        write(STATE_VA, bytes([1]))
        call(H1TOG, frame=[0xF0, 0x10])
        check(read(STATE_VA, 1)[0] == 0, "H1 toggle: 1 -> 0")
        call(H1TOG, frame=[0xF0, 0x10])
        check(read(STATE_VA, 1)[0] == 1, "H1 toggle: 0 -> 1")

        # 5. restore and confirm engine still reads state
        write(STATE_VA, bytes([6]))
        h = call(HELPER)
        d0 = d0of(h)
        check(d0 is not None and (d0 - TABLE) // 0x3C == 6, "engine consumes toggled state (record 6)")
        write(STATE_VA, bytes([1]))

        stats = api({"op": "stats"}).get("stats", {})
        insns = stats.get("insns", 0)
        faults = stats.get("faults", stats.get("fault", 0))
        print(f"  insns={insns} faults={faults}")
        check(not faults, "no emulator faults")
    p.terminate()
    try:
        p.wait(timeout=10)
    except Exception:
        p.kill()
    print("RESULT:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
