#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.23-DIAG_H: one-shot locator for the CAPTURE HEIGHT source.

Real-camera v1.0.23 (G card, SHA 3bb8ed97): Panorama shot = 5184x3888.
Width changed 4544 -> 5184 (our stride8/u32 edits work) but HEIGHT stayed
3888 even though we wrote 1920 into all three 7:6 rows.  So the capture
height is read from a DIFFERENT table than the width.

This diagnostic does NOT change any width.  It changes every plausible
4:3 / size-class height slot (all stock 3888 = 0x0f30) to a DISTINCT
marker value.  Flash it, shoot ONE Panorama photo, read its pixel height:

    1001 -> u16whcode row0 (4:3) height        @0x4E9CD0
    1102 -> stride8 id2 (4:3) height           @0xB17432
    1203 -> u32 id1 (4:3) height               @0xB96240
    1304 -> size-class row0 height             @0x4DEC08
    1405 -> size-class row1 height             @0x4DEC1C
    1506 -> u32 id7 (7:6 mirror) height        @0xB96288
    still 3888 -> none of these: height comes from code / another path

Built on v1.0.23.  This is a THROWAWAY diagnostic: do not keep it on the
card.  Restore v1.0.23 (or flash the final v1.0.24) afterwards.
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

BASE_FW = ROOT / "firmware/E125_v1.0.23_XPAN_CAPTURE2.BIN"
OUT = ROOT / "firmware/E125_v1.0.23_DIAG_H.BIN"
PJ = ROOT / "patches/E125_v1.0.23_DIAG_H.patch.json"

# (offset, marker, label)
ITEMS = [
    (0x4E9CD0, 1001, "u16whcode row0 4:3 height"),
    (0xB17432, 1102, "stride8 id2 4:3 height"),
    (0xB96240, 1203, "u32 id1 4:3 height"),
    (0x4DEC08, 1304, "size-class row0 height"),
    (0x4DEC1C, 1405, "size-class row1 height"),
    (0xB96288, 1506, "u32 id7 mirror height"),
]


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def check(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def main():
    raw = BASE_FW.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])
    ranges = load_ranges(bytes(body))
    edits = []
    for off, marker, label in ITEMS:
        old = bytes(body[off:off + 2])
        check(old == struct.pack("<H", 3888),
              f"{label} @{off:#x}: {old.hex()} != 0f30")
        new = struct.pack("<H", marker)
        edits.append((off, new, old, label))

    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)
    for off, new, _, _ in edits:
        body[off:off + len(new)] = new

    new_head = bytearray(b0["head"])
    new_tail = bytearray(b0["tail"])
    h = bytearray(new_head)
    h[0x1C:0x20] = b"\x00" * 4
    tb = bytearray(new_tail)
    tb[0x1C:0x20] = b"\x00" * 4
    ck = (-(sum32(bytes(h)) + sum32(bytes(body)) + sum32(bytes(tb)))) & 0xFFFFFFFF
    new_tail[0x1C:0x20] = struct.pack("<I", ck)
    enc = scramble(bytes(body)) if b0["flags"] else bytes(body)
    out = bytearray()
    for i, blk in enumerate(blocks):
        out += (bytes(new_head) + enc + bytes(new_tail)) if i == 0 else \
               (blk["head"] + blk["body"] + blk["tail"])
    check(len(out) == len(raw), "output size changed")
    chk = parse_blocks(bytes(out))[0]
    ch = bytearray(chk["head"])
    ch[0x1C:0x20] = b"\x00" * 4
    cb = descramble(chk["body"]) if chk["flags"] else chk["body"]
    ok = (sum32(bytes(ch)) + sum32(cb) + sum32(chk["tail"])) & 0xFFFFFFFF
    check(ok == 0, f"block0 checksum failed: 0x{ok:08X}")

    OUT.write_bytes(out)
    pj = {
        "format": "e125-fw-byte-patches/1",
        "version": "v1.0.23-DIAG_H",
        "feature": "throwaway one-shot locator for capture height source",
        "base": {"file": BASE_FW.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "read_me": "Flash, shoot ONE Panorama JPG, read its height: "
                   "1001=u16whcode row0 / 1102=stride8 id2 / 1203=u32 id1 / "
                   "1304=sizeClass row0 / 1405=sizeClass row1 / "
                   "1506=u32 id7 mirror / 3888=none of these",
        "patches": [
            {"decoded_body_offset": hex(o), "before": old.hex(), "after": n.hex(), "label": lbl}
            for o, n, old, lbl in edits
        ],
    }
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"base   : {BASE_FW.name}")
    print(f"edits  : {len(edits)}")
    for o, n, old, lbl in edits:
        print(f"  {lbl:34s} @{o:#x} {old.hex()} -> {n.hex()}")
    print(f"sha256 : {sha256(bytes(out))}")
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


if __name__ == "__main__":
    main()
