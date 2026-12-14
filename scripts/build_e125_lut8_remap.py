#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E125 v1.0.19 — make the two calibrated LOOKs reachable from the stock menu.

Baseline: v1.0.18 (engine 8-way, records 6/7 calibrated, real-camera-safe
first six).  This build changes ONLY:

  1. the 8-byte mode->record LUT: mode 3 -> record 7 (Kodachrome64),
     mode 5 -> record 6 (Velvia).  These are two of the five mode ids the
     stock menu actually emits (0/1/2/3/5).
  2. eight nameptrs (4 descriptor tables x slots 3 and 4) so those two menu
     entries display "Velvia" / "Kodachrome64" using the strings already
     placed in the cave by v1.0.18.

No menu-table resize, no property-allowed-list change, no new code paths.
The first four menu entries keep their exact record mapping.  Cost: the two
old looks on those slots (Polaroid / Cross Proc.) are replaced in the menu.

Emulator proof (scripts/probe_look_trigger.py): rewriting LUT[1] to 6/7 makes
the helper return TABLE+6*0x3C / TABLE+7*0x3C, so these records are consumed.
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
BASE_FW = str(ROOT / "firmware" / "E125_v1.0.18_LUT8_ENGINE.BIN")
OUT = str(ROOT / "firmware" / "E125_v1.0.19_LUT8_REMAP.BIN")
PJ = str(ROOT / "patches" / "E125_v1.0.19_LUT8_REMAP.patch.json")

LUT_OFF = CAVE + 0x8C
OLD_LUT = bytes([1, 2, 3, 5, 0, 4, 6, 7])
# mode 3 (menu slot 4) -> record 7 Kodachrome64
# mode 5 (menu slot 3) -> record 6 Velvia
NEW_LUT = bytes([1, 2, 3, 7, 0, 6, 6, 7])

TABLES = (0x126B4F8, 0x126E518, 0x1278FB0, 0x127C048)
NAME_VELVIA = CAVE_VA + 0x240          # "Velvia\0"
NAME_KODACHROME = CAVE_VA + 0x247      # "Kodachrome64\0"
# slot 3 (tail 5 -> Velvia), slot 4 (tail 3 -> Kodachrome64)
SLOT_REBIND = {3: NAME_VELVIA, 4: NAME_KODACHROME}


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

    # section gate before any write
    regions = [(LUT_OFF, 8, "mode->record LUT")]
    for t in TABLES:
        for slot in SLOT_REBIND:
            regions.append((t + 12 * slot + 4, 4, f"nameptr table {t:#x} slot {slot}"))
    for off, ln, label in regions:
        sec = check_loaded(ranges, off, ln, label)
        print(f"  OK  {label:<38} {off:#010x}+{ln}B -> {sec}")
    check_no_overlap(regions)
    print("  OK  no write-region overlap")

    # sanity: base is v1.0.18 with known LUT / names
    assert bytes(body[LUT_OFF:LUT_OFF + 8]) == OLD_LUT, "unexpected base LUT"
    assert bytes(body[CAVE + 0x240:CAVE + 0x240 + 20]) == \
        b"Velvia\x00Kodachrome64\x00", "unexpected cave names"
    print("  base v1.0.18 verified")

    # 1) LUT remap
    add(LUT_OFF, NEW_LUT, "LUT: mode3->rec7, mode5->rec6", OLD_LUT)

    # 2) nameptr rebinding; verify old pointers are inside the original 6-name area
    for t in TABLES:
        for slot, want in SLOT_REBIND.items():
            off = t + 12 * slot + 4
            old = struct.unpack_from("<I", body, off)[0]
            assert CAVE_VA + 0x200 <= old < CAVE_VA + 0x240, \
                f"unexpected nameptr at {off:#x}: {old:#x}"
            add(off, struct.pack("<I", want),
                f"table {t:#x} slot{slot} name -> {want - CAVE_VA:#x}",
                struct.pack("<I", old))
    print(f"  rebound {len(TABLES) * len(SLOT_REBIND)} nameptrs")

    # container rebuild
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
    assert (sum32(bytes(ch)) + sum32(cbody) + sum32(chk["tail"])) & 0xFFFFFFFF == 0
    assert cbody == bytes(body)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "wb").write(out)
    print(f"\nwrote {OUT}")
    print(f"  size {len(out):,} sha256 {sha256(bytes(out))}")
    print(f"  patches {len(patches)} changed {sum(len(p['new']) // 2 for p in patches)} B")

    pj = {
        "format": "e125-fw-byte-patches/1",
        "profile": "E125 v1.0.19 LUT8 remap: Velvia/Kodachrome64 into stock menu",
        "base": {"file": os.path.basename(BASE_FW), "sha256": sha256(raw)},
        "output": {"file": os.path.basename(OUT), "sha256": sha256(bytes(out)), "size": len(out)},
        "scope": "menu-safe LUT remap; slots 3/4 become Velvia/Kodachrome64, Polaroid/CrossProc drop out",
        "patches": patches,
    }
    json.dump(pj, open(PJ, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"  patch json {PJ}")


if __name__ == "__main__":
    main()
