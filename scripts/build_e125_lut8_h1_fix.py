#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.37: fix the Custom LUT row placement.

Root cause fixed here:
  - v1.0.32 replaced the "Firmware" row (sid=0x86) in table 0x122CF00, which is
    actually the J1/J2 Utility page -> on the real camera it clobbered
    "view firmware version".  We restore that row to stock.
  - The real Setup Menu H1 (Record/Delete) page is table 0x1211B58 (mirror
    0x12312C0).  We repurpose its "Lens Info Settings" row (sid=0xAE9) into a
    "Custom LUT" row (kind=1, direct pointer to the existing ASCII string),
    which lands immediately after "Copyright Settings" -- matching the
    user's reference screenshot.

Everything else (8-slot LUT engine, 8 record table, .cube slot, picture-mode
binding via 0x6F) is inherited byte-for-byte from v1.0.36.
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
BASE = ROOT / "firmware/E125_v1.0.36_LUT8_EVENTBIND.BIN"
STOCK = ROOT / "firmware/E125_v1.0.15_STAGE13_LOOK.BIN"
OUT = ROOT / "firmware/E125_v1.0.37_LUT8_H1_FIX.BIN"
PJ = ROOT / "patches/E125_v1.0.37_LUT8_H1_FIX.patch.json"

FW_ROW = 0x122CF84              # J1/J2 Utility page "Firmware" row
H1_ROW = 0x1211C0C              # H1 "Lens Info Settings" row
H1_ROW_MIRROR = 0x1231374       # mirror copy
STR_OFF = 0x12C5DA4             # existing "Custom LUT\0" string (v1.0.32 cave)
STR_VA = IB + STR_OFF
CUSTOM_LABEL = b"Custom LUT\x00"


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def check(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def main():
    raw = BASE.read_bytes()
    stock_raw = STOCK.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])
    stock_b0 = parse_blocks(stock_raw)[0]
    stock_body = descramble(stock_b0["body"]) if stock_b0["flags"] else stock_b0["body"]
    ranges = load_ranges(bytes(body))
    edits = []

    def add(off, new, label, old=None):
        new = bytes(new)
        old = bytes(body[off:off + len(new)]) if old is None else bytes(old)
        edits.append((off, new, old, label))

    # Sanity 1: current v1.0.36 still has the wrong Firmware row + existing label
    k, s, p, v = struct.unpack_from("<HHII", body, FW_ROW)
    check((k, s) == (1, 0x1B), f"FW row not the v1.0.32 repurposed row: {k:#x},{s:#x}")
    check(body[STR_OFF:STR_OFF + len(CUSTOM_LABEL)] == CUSTOM_LABEL, "Custom LUT string missing")

    # Sanity 2: H1 rows are the Lens Info row (kind=4, sid=0xAE9)
    for off in (H1_ROW, H1_ROW_MIRROR):
        k, s, p, v = struct.unpack_from("<HHII", body, off)
        check((k, s) == (4, 0xAE9), f"H1 row @{off:#x} not Lens Info: {k:#x},{s:#x}")

    # Sanity 3: label string VA lands inside loaded cave
    assert STR_VA == 0x612E6DC4

    # Patch 1: restore stock Firmware row (12 bytes)
    stock_row = bytes(stock_body[FW_ROW:FW_ROW + 12])
    check(struct.unpack_from("<HH", stock_row, 0) == (4, 0x86), "stock FW row unexpected")
    add(FW_ROW, stock_row, "Restore J1/J2 Utility Firmware row (view firmware version)")

    # Patch 2+3: H1 Lens Info -> Custom LUT (kind=1, sid=0x1B, direct string ptr, keep val)
    for off, label in [(H1_ROW, "H1 row: Lens Info -> Custom LUT"),
                       (H1_ROW_MIRROR, "H1 mirror row: Lens Info -> Custom LUT")]:
        _, _, _, val = struct.unpack_from("<HHII", body, off)
        add(off, struct.pack("<HHII", 1, 0x1B, STR_VA, val), label)

    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)
    for off, new, _, _ in edits:
        body[off:off + len(new)] = new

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
    PJ.write_text(json.dumps({
        "format": "e125-fw-byte-patches/1", "version": "v1.0.37",
        "feature": "Move Custom LUT row into Setup Menu H1; restore Firmware row",
        "base": {"file": BASE.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "patches": [{"decoded_body_offset": hex(o), "before": old.hex(),
                     "after": n.hex(), "label": lbl} for o, n, old, lbl in edits],
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print("edits", len(edits), "sha256", sha256(bytes(out)))


if __name__ == "__main__":
    main()
