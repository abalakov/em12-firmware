#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.35: trigger hook framework for H1 Custom LUT / Q-LUT button.

The Stage13 helper (@cave+0x60) reads mode via `call 0x602da602`, a property
getter trampoline returning property 0xD3 (picture mode).  In nvram-off
emulation there is no real setting-write event stream and E125's button
function handler chain is not yet located.  This build installs the hook
INFRASTRUCTURE and proves the full data path end-to-end:

  * helper's mode read is redirected to a cave stub returning a RAM `state`
    byte (0..7) instead of property 0xD3;
  * two entry stubs are installed and callable by debug API:
      - H1_on/off  : toggle state between look 0 (stock-ish) and look 1
      - QLUT_cycle : state = (state + 1) mod 8 (via a lookup table)

The H1 setup row and Q-LUT button-function rows/strings from v1.0.33/34
are kept byte-for-byte.  Binding the physical button/menu-OK event to call
these stubs is the last step and needs E125's event-handler address (or a
real-camera calibration); see the report.

Layout (all in sec6 cave, loaded, no overlap):
  +0x680  state byte        (init 1)
  +0x6A0  reader stub       (helper calls this; returns state as mode)
  +0x6C0  H1 toggle stub    (state = TOGTAB[state])
  +0x6E0  Q-LUT cycle stub  (state = CYCTAB[state])
  +0x700  cycle table [1,2,3,4,5,6,7,0]
  +0x708  toggle table [0,1,1,1,1,1,1,1]   (0<->1, others ->1)
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

IB = 0x60021020
CAVE = 0x12C58A4
CAVE_VA = IB + CAVE
BASE = ROOT / "firmware/E125_v1.0.34_LUT8_PIPELINE.BIN"
OUT = ROOT / "firmware/E125_v1.0.35_LUT8_TRIGGER.BIN"
PJ = ROOT / "patches/E125_v1.0.35_LUT8_TRIGGER.patch.json"

STATE = CAVE + 0x680
READER = CAVE + 0x6A0
H1TOG = CAVE + 0x6C0
QLUTC = CAVE + 0x6E0
CYCTAB = CAVE + 0x700
TOGTAB = CAVE + 0x708
HELPER_CALL = 0x66               # 0x612e692a - CAVE_VA(0x612e68c4)
STATE_VA, READER_VA = IB + STATE, IB + READER
CYCTAB_VA, TOGTAB_VA = IB + CYCTAB, IB + TOGTAB
CALL_VA = CAVE_VA + HELPER_CALL  # 0x612e692a


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def check(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def stub_read_state():
    """Return the state byte in d0 (for the helper's mode read)."""
    s = bytearray()
    s += bytes([0xfc, 0xdc]) + struct.pack("<I", STATE_VA)  # mov STATE_VA,a0
    s += bytes([0x00, 0xf4, 0x00])                          # clr d0; movbu (d0,a0),d0
    s += bytes([0xdf, 0x00, 0x04])                          # ret
    return bytes(s)


def stub_via_table(table_va):
    """state = TABLE[state]  (read state, lookup, write back)."""
    s = bytearray()
    s += bytes([0xfc, 0xdd]) + struct.pack("<I", STATE_VA)  # a1 = state addr
    s += bytes([0x00, 0xf4, 0x01])                          # d0 = state
    s += bytes([0xfc, 0xdc]) + struct.pack("<I", table_va)  # a0 = table
    s += bytes([0xf4, 0x00])                                # d0 = TABLE[state]
    s += bytes([0xfc, 0xdc]) + struct.pack("<I", STATE_VA)  # a0 = state addr
    s += bytes([0x60])                                      # mov d0,(a0)
    s += bytes([0xdf, 0x00, 0x04])                          # ret
    return bytes(s)


def main():
    raw = BASE.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])
    ranges = load_ranges(bytes(body))
    edits = []

    def add(off, new, label, old=None):
        new = bytes(new)
        old = bytes(body[off:off + len(new)]) if old is None else bytes(old)
        edits.append((off, new, old, label))

    # --- sanity: base is v1.0.34 with known helper call / 8-slot engine ---
    orig = bytes(body[CAVE + HELPER_CALL:CAVE + HELPER_CALL + 7])
    check(orig == bytes.fromhex("ddd83cfffe0004"), f"unexpected helper call {orig.hex()}")
    check(struct.unpack_from("<I", body, CAVE + 0x83)[0] == CAVE_VA + 0x300,
          "base not 8-slot engine")
    check(bytes(body[CAVE + 0x500:CAVE + 0x50B]) == b"Custom LUT\0", "H1 label missing")

    # --- sanity: caves free ---
    for off, n in [(STATE, 1), (READER, 0x20), (H1TOG, 0x20), (QLUTC, 0x20),
                   (CYCTAB, 8), (TOGTAB, 8)]:
        check(set(body[off:off + n]) == {0xFF}, f"cave {off:#x}+{n} not free")

    # 1. helper mode read: call reader stub (dd rel32; target = o + disp)
    disp = (READER_VA - CALL_VA) & 0xFFFFFFFF
    newcall = bytes([0xdd]) + struct.pack("<I", disp) + bytes([0x00, 0x04])
    add(CAVE + HELPER_CALL, newcall, "helper mode read -> state reader stub")

    # 2. state byte init = 1
    add(STATE, bytes([1]), "LUT state byte (init look=1)")

    # 3/4/5. stubs
    rs = stub_read_state()
    add(READER, rs + b"\xff" * (0x20 - len(rs)), "reader stub")
    ts = stub_via_table(TOGTAB_VA)
    add(H1TOG, ts + b"\xff" * (0x20 - len(ts)), "H1 toggle stub")
    cs = stub_via_table(CYCTAB_VA)
    add(QLUTC, cs + b"\xff" * (0x20 - len(cs)), "Q-LUT cycle stub")

    # 6. tables
    add(CYCTAB, bytes([1, 2, 3, 4, 5, 6, 7, 0]), "Q-LUT cycle table (+1 mod 8)")
    add(TOGTAB, bytes([1, 0, 1, 1, 1, 1, 1, 1]), "H1 toggle table (0<->1)")

    # --- gates ---
    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)

    for off, new, _, _ in edits:
        body[off:off + len(new)] = new

    # --- container rebuild ---
    new_head = bytearray(b0["head"])
    new_tail = bytearray(b0["tail"])
    h = bytearray(new_head); h[0x1C:0x20] = b"\x00" * 4
    tb = bytearray(new_tail); tb[0x1C:0x20] = b"\x00" * 4
    ck = (-(sum32(bytes(h)) + sum32(bytes(body)) + sum32(bytes(tb)))) & 0xFFFFFFFF
    new_tail[0x1C:0x20] = struct.pack("<I", ck)
    enc = scramble(bytes(body)) if b0["flags"] else bytes(body)
    out = bytearray()
    for i, blk in enumerate(blocks):
        out += (bytes(new_head) + enc + bytes(new_tail)) if i == 0 else \
               (blk["head"] + blk["body"] + blk["tail"])
    check(len(out) == len(raw), "output size changed")
    chk = parse_blocks(bytes(out))[0]
    ch = bytearray(chk["head"]); ch[0x1C:0x20] = b"\x00" * 4
    cb = descramble(chk["body"]) if chk["flags"] else chk["body"]
    check((sum32(bytes(ch)) + sum32(cb) + sum32(chk["tail"])) & 0xFFFFFFFF == 0,
          "block0 checksum failed")

    OUT.write_bytes(out)
    pj = {
        "format": "e125-fw-byte-patches/1",
        "version": "v1.0.35",
        "feature": "trigger hook framework: helper reads RAM state; H1/Q-LUT entry stubs",
        "base": {"file": BASE.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "layout": {"state": hex(STATE_VA), "reader": hex(READER_VA),
                   "h1_toggle": hex(IB + H1TOG), "qlut_cycle": hex(IB + QLUTC),
                   "cycle_table": hex(CYCTAB_VA), "toggle_table": hex(TOGTAB_VA)},
        "scope_note": ("Hook infrastructure + data-path only. Physical button/menu "
                       "OK -> entry stub event binding is NOT wired; needs E125 "
                       "event-handler address or real-camera calibration. Entry "
                       "stubs are verified by direct call in the emulator."),
        "patches": [
            {"decoded_body_offset": hex(o), "before": old.hex(), "after": n.hex(),
             "label": lbl}
            for o, n, old, lbl in edits
        ],
    }
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"base   : {BASE.name}")
    print(f"edits  : {len(edits)} ({sum(len(n) for _, n, _, _ in edits)} B)")
    print(f"sha256 : {sha256(bytes(out))}")
    print(f"stubs  : reader={READER_VA:#x} h1tog={IB+H1TOG:#x} qlut={IB+QLUTC:#x}")
    print(f"out    : {OUT}")


if __name__ == "__main__":
    main()
