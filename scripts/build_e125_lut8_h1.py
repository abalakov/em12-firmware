#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.32: put a Custom LUT row in E125's native Setup Menu (H1 equivalent).

This is the UI-only stage requested by the user: the row lives in the same
Setup Menu as Card Setup / Rec View / Firmware, not in the picture-mode menu.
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
BASE = ROOT / "firmware/E125_v1.0.15_STAGE13_LOOK.BIN"
OUT = ROOT / "firmware/E125_v1.0.32_LUT8_H1.BIN"
PJ = ROOT / "patches/E125_v1.0.32_LUT8_H1.patch.json"

STR_OFF = 0x12C5DA4          # sec6 cave, already used by v1.0.29 for names
STR_VA = IB + STR_OFF
STR2_OFF = STR_OFF + 0x20
STR2_VA = IB + STR2_OFF
SETUP_ROWS = 0x122CF00       # Setup Menu 12-byte descriptor rows
ROW_FIRMWARE = SETUP_ROWS + 11 * 12   # sid 0x86 = Firmware
LABEL = b"Custom LUT\x00"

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
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])
    ranges = load_ranges(bytes(body))
    edits = []

    def add(off, new, label, old=None):
        new = bytes(new)
        old = bytes(body[off:off + len(new)]) if old is None else bytes(old)
        edits.append((off, new, old, label))

    # sanity: the row we replace is the stock Firmware row
    kind, sid, ptr, val = struct.unpack_from("<HHII", body, ROW_FIRMWARE)
    check((kind, sid) == (4, 0x86), f"setup row is not Firmware: kind={kind} sid={sid:#x}")
    check(set(body[STR_OFF:STR_OFF + len(LABEL)]) == {0xFF}, "string cave not free")

    add(STR_OFF, LABEL, "Custom LUT label")
    # kind 1 + direct pointer, same encoding v1.0.29 used for LUT names
    add(ROW_FIRMWARE,
        struct.pack("<HHII", 1, 0x1B, STR_VA, val),
        "Setup Menu: Firmware -> Custom LUT")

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
        "format": "e125-fw-byte-patches/1", "version": "v1.0.32",
        "feature": "UI-only: Custom LUT row in native Setup Menu",
        "base": {"file": BASE.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "patches": [{"decoded_body_offset": hex(o), "before": old.hex(),
                     "after": n.hex(), "label": lbl} for o, n, old, lbl in edits],
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print("edits", len(edits), "sha256", sha256(bytes(out)))


if __name__ == "__main__":
    main()
