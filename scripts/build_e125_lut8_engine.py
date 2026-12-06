#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E125 v1.0.18 — extend the Stage13 film-LOOK engine from 6 to 8 records.

Baseline: v1.0.15 (Stage13 LOOK, real-camera accepted).  The XPAN geometry
(v1.0.17) is intentionally NOT included: this is a clean engine-only build.

Stage13 helper (unchanged, decoded in decode_stage13.py):
    d0 = property 0xD3 ; clamp < 8 ; LUT[mode] (blob+0x8C) ;
    a0 = TABLE(blob+0x94) + LUT[mode]*0x3C       (record table, 24 i16/record)

Stock v1.0.15 blob:
    +0x8C  LUT      [1,2,3,5,0,4,0,0]   mode 6/7 -> record 0 (default)
    +0x94  table    6 records x 0x3C = 0x168 B, ends 0x1FC
    +0x200 names    6 ASCII LOOK names, ends 0x239

The engine is already 8-slot capable: `clamp < 8`, an 8-byte LUT, and a
0x3C-stride table.  Only the last two LUT entries and two records are missing.

v1.0.18 layout (cave at 0x12C58A4, sec6, 0xFF run):
    +0x00..0x8B  wrapper + helper          (unchanged)
    +0x8C        LUT [1,2,3,5,0,4,6,7]     (mode 6->rec6, 7->rec7)
    +0x94..0x29F (old table, left intact, harmless)
    +0x200       names 6 (unchanged, descriptor nameptrs still valid)
    +0x240       2 new ASCII names
    +0x300       NEW 8-record table (0x1E0 B); helper imm32 at +0x83 retargeted

UI scope: E125 has only 6 picture-mode descriptor slots (entry 7 onward is
the exposure-compensation menu), so modes 6/7 have no menu entry.  This build
makes the *engine* 8-wide and is ready for any trigger path that can make
property 0xD3 return 6 or 7; the menu/trigger is a separate, later change.
"""
import hashlib
import json
import os
import struct
import sys

from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

IB = 0x60021020
CAVE = 0x12C58A4
CAVE_VA = IB + CAVE
BASE_FW = str(ROOT / "firmware" / "E125_v1.0.15_STAGE13_LOOK.BIN")
OUT = str(ROOT / "firmware" / "E125_v1.0.18_LUT8_ENGINE.BIN")
PJ = str(ROOT / "patches" / "E125_v1.0.18_LUT8_ENGINE.patch.json")

NEW_TABLE = 0x300
NEW_NAMES = 0x240
NEW_LUT = [1, 2, 3, 5, 0, 4, 6, 7]
# two extra film records (24 signed halfwords, stride 0x3C).  Derived from the
# Classic-Neg / Polaroid families with small deliberate deltas so the two new
# looks are distinct without inventing a new colour pipeline.
REC6 = (0, -60, 0, -100, -7000, -25, 4500, 25, -6000, -25, -5500, -200,
        1200, -100, 0, -50, -6000, 25, 3500, 25, -7000, -100, 0, -150)
REC7 = (2100, 50, 0, 0, 2100, -25, 2100, -25, 2100, 0, 3200, 0,
        0, 25, 1100, -25, 1100, 0, 3200, -25, 3200, 0, 3200, 25)
NEW_NAME_BYTES = b"Velvia 50\x00Kodachrome\x00"


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def main():
    raw = open(BASE_FW, "rb").read()
    blocks = parse_blocks(raw)
    assert len(blocks) == 5 and blocks[0]["flags"] == 0x100
    body = bytearray(descramble(blocks[0]["body"]))
    ranges = load_ranges(bytes(body))
    patches = []

    def add(off, new, note, old=None):
        old = bytes(body[off:off + len(new)]) if old is None else old
        body[off:off + len(new)] = new
        patches.append({"offset": hex(off), "old": old.hex(),
                        "new": bytes(new).hex(), "note": note})

    # 0) section gate before any write
    regions = [
        (CAVE + 0x8C, 8, "8-way mode LUT"),
        (CAVE + 0x83, 4, "helper table imm32"),
        (CAVE + NEW_NAMES, len(NEW_NAME_BYTES), "2 extra LOOK names"),
        (CAVE + NEW_TABLE, 8 * 0x3C, "8-record table"),
    ]
    for off, ln, label in regions:
        sec = check_loaded(ranges, off, ln, label)
        print(f"  OK  {label:<22} {off:#010x}+{ln}B -> {sec}")
    check_no_overlap(regions)
    print("  OK  no write-region overlap")

    # 1) sanity: base blob is the known v1.0.15 Stage13 blob
    blob = bytes(body[CAVE:CAVE + 0x240])
    assert list(blob[0x8C:0x94]) == [1, 2, 3, 5, 0, 4, 0, 0], "unexpected LUT"
    assert struct.unpack_from("<I", blob, 0x83)[0] == CAVE_VA + 0x94, "unexpected table ptr"
    assert set(body[CAVE + 0x240:CAVE + 0x4E0]) == {0xFF}, "cave extension not free"
    old_records = [bytes(blob[0x94 + k * 0x3C:0x94 + (k + 1) * 0x3C]) for k in range(6)]
    print(f"  base blob OK, 6 records read, cave {0x4E0:#x}B free")

    # 2) 8-way LUT
    add(CAVE + 0x8C, bytes(NEW_LUT), "mode->record LUT 6/7: 0 -> 6/7",
        bytes([1, 2, 3, 5, 0, 4, 0, 0]))

    # 3) retarget helper's record-table imm32 from +0x94 to +0x300
    add(CAVE + 0x83, struct.pack("<I", CAVE_VA + NEW_TABLE),
        "helper record table -> +0x300 (8 slots)",
        struct.pack("<I", CAVE_VA + 0x94))

    # 4) 2 extra ASCII names
    add(CAVE + NEW_NAMES, NEW_NAME_BYTES, "LOOK names 7/8: Velvia 50, Kodachrome")

    # 5) 8-record table (first 6 copied byte-for-byte, 2 new)
    table = bytearray(0x1E0)
    # records 0..5: copy all 60 bytes verbatim (the trailing 12B are garbage
    # in v1.0.15 but must be preserved byte-for-byte for a clean audit).
    for k, rec in enumerate(old_records):
        table[k * 0x3C:(k + 1) * 0x3C] = rec
    # records 6/7: 24 halfwords + 0xFF trailing 12B
    for k, rec in ((6, REC6), (7, REC7)):
        struct.pack_into("<24h", table, k * 0x3C, *rec)
        table[k * 0x3C + 48:(k + 1) * 0x3C] = b"\xff" * 0xC
    add(CAVE + NEW_TABLE, bytes(table), "8-record LOOK table", b"\xff" * 0x1E0)

    # 6) container rebuild, same checksum rule as build_e125_stage13.py
    head, tail = bytearray(blocks[0]["head"]), bytearray(blocks[0]["tail"])
    h = bytearray(head); h[0x1C:0x20] = b"\0" * 4
    tb = bytearray(tail); tb[0x1C:0x20] = b"\0" * 4
    ck = (-(sum32(bytes(h)) + sum32(bytes(body)) + sum32(bytes(tb)))) & 0xFFFFFFFF
    tail[0x1C:0x20] = struct.pack("<I", ck)
    enc = scramble(bytes(body)) if blocks[0]["flags"] else bytes(body)
    out = bytearray()
    for i, blk in enumerate(blocks):
        out += (bytes(head) + enc + bytes(tail)) if i == 0 else \
               (blk["head"] + blk["body"] + blk["tail"])
    assert len(out) == len(raw)
    chk = parse_blocks(bytes(out))[0]
    ch = bytearray(chk["head"]); ch[0x1C:0x20] = b"\0" * 4
    cbody = descramble(chk["body"]) if chk["flags"] else chk["body"]
    ok = (sum32(bytes(ch)) + sum32(cbody) + sum32(chk["tail"])) & 0xFFFFFFFF
    assert ok == 0, f"checksum failed {ok:#x}"
    assert cbody == bytes(body)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "wb").write(out)
    print(f"wrote {OUT}")
    print(f"  size {len(out):,} sha256 {sha256(bytes(out))}")
    print(f"  patches {len(patches)} changed {sum(len(p['new'])//2 for p in patches)} B")

    pj = {
        "format": "e125-fw-byte-patches/1",
        "profile": "E125 v1.0.18 Stage13 engine 6->8 LOOK records",
        "base": {"file": os.path.basename(BASE_FW), "sha256": sha256(raw)},
        "output": {"file": os.path.basename(OUT), "sha256": sha256(bytes(out)), "size": len(out)},
        "scope": "engine-only; UI picture-mode has 6 slots, modes 6/7 have no menu entry",
        "patches": patches,
    }
    os.makedirs(os.path.dirname(PJ), exist_ok=True)
    json.dump(pj, open(PJ, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"  patch json {PJ}")


if __name__ == "__main__":
    main()
