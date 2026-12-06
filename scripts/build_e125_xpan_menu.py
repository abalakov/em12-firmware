#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.21: make the 65:24 Panorama aspect selectable in E125's menus.

v1.0.17/v1.0.20 repurposed the hidden aspect id 6 (7:6 -> 65:24) and relabelled
the 17:9 menu slot as Panorama (value 6, string 0xF1), but never touched the
aspect *validator* -- so id 6 was not an allowed value and the menu simply did
not render it.  This build ports the two upstream E139 stages that are required
for the option to appear:

  stage2a: aspect validator (sid 0x10E) allowed-list [1,3,2,4,9] -> [1,3,2,4,9,6]
           new u8 list in the sec6 cave; record's list pointer + count updated.
  stage2e: stills restriction rule ("IF setting44==0 -> MAP") gains {6,6}, so
           choosing 6 in stills is not coerced back to 1 (16:9).

E125 anchors (body offsets, IB = 0x60021020):
  validator rec    0x4CF7AC (VA 0x604F07CC)  sid 0x10E
    list ptr @+4    0x4CF7B0 -> 0x604ED6FA (list [1,3,2,4,9])
    count   @+12   0x4CF7B8 = 5
  restriction rule 0x47F618 (VA 0x604A0638)
    cp @+0 -> cond {0x2c,0,0,0}, cn=1
    mp @+8 -> 0x604A0560 (map [(1,1),(3,3),(2,2),(4,4),(9,9),(10,1)]), mn=6
  cave: sec6 0x12C5B00 (new list) / 0x12C5B20 (new map), all 0xFF, loaded.

Only these two stages are added; geometry (v1.0.17) and LV boxes (v1.0.20) are
inherited unchanged from the base firmware.
"""
import hashlib
import json
import struct
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

IB = 0x60021020
BASE_FW = ROOT / "firmware/E125_v1.0.20_XPAN_LVBOX.BIN"
OUT = ROOT / "firmware/E125_v1.0.21_XPAN_MENU.BIN"
PJ = ROOT / "patches/E125_v1.0.21_XPAN_MENU.patch.json"

# validator
VREC = 0x4CF7AC
VLIST_STOCK = [1, 3, 2, 4, 9]
# restriction rule
RULE = 0x47F618
MAP_STOCK = [(1, 1), (3, 3), (2, 2), (4, 4), (9, 9), (10, 1)]
# cave
NEW_LIST = 0x12C5B00
NEW_MAP = 0x12C5B20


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
    edits = []  # (off, new, old, label)

    def add(off, new, label, old=None):
        new = bytes(new)
        old = bytes(body[off:off + len(new)]) if old is None else bytes(old)
        edits.append((off, new, old, label))

    # --- stage2a: validator allowed values [1,3,2,4,9] -> [...6] ---
    # sanity: record is stock (sid 0x10E, ptr to old list, count 5)
    sid = struct.unpack_from("<H", body, VREC)[0]
    check(sid == 0x10E, f"validator sid {sid:#x} != 0x10E")
    old_ptr = struct.unpack_from("<I", body, VREC + 4)[0]
    old_cnt = struct.unpack_from("<H", body, VREC + 12)[0]
    check(old_cnt == 5, f"validator count {old_cnt} != 5")
    check(list(body[old_ptr - IB:old_ptr - IB + 5]) == VLIST_STOCK, "stock validator list differs")
    # write new list in cave
    new_list = bytes(VLIST_STOCK + [6])
    check(set(body[NEW_LIST:NEW_LIST + len(new_list)]) == {0xFF}, "new-list cave not free")
    add(NEW_LIST, new_list, "stage2a new validator list [1,3,2,4,9,6]")
    # record pointer -> new list (VA), count -> 6
    add(VREC + 4, struct.pack("<I", IB + NEW_LIST), "stage2a validator list ptr")
    add(VREC + 12, struct.pack("<H", 6), "stage2a validator count 5->6")

    # --- stage2e: stills restriction rule map gains {6,6} ---
    cp = struct.unpack_from("<I", body, RULE)[0]
    cn = struct.unpack_from("<H", body, RULE + 4)[0]
    mp = struct.unpack_from("<I", body, RULE + 8)[0]
    mn = struct.unpack_from("<H", body, RULE + 12)[0]
    check((cn, mn) == (1, 6), f"rule counts {cn}/{mn} != 1/6")
    check(list(body[cp - IB:cp - IB + 4]) == [0x2C, 0, 0, 0], "rule condition != stills(44==0)")
    got = [struct.unpack_from("<HH", body, mp - IB + 4 * k) for k in range(6)]
    check(got == MAP_STOCK, f"rule map differs: {got}")
    new_map = b"".join(struct.pack("<HH", *e) for e in MAP_STOCK + [(6, 6)])
    check(set(body[NEW_MAP:NEW_MAP + len(new_map)]) == {0xFF}, "new-map cave not free")
    add(NEW_MAP, new_map, "stage2e new rule map (+{6,6})")
    add(RULE + 8, struct.pack("<I", IB + NEW_MAP), "stage2e rule map ptr")
    add(RULE + 12, struct.pack("<H", 7), "stage2e rule map count 6->7")

    # --- section gate + overlap ---
    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)

    # apply
    for off, new, old, label in edits:
        body[off:off + len(new)] = new

    # --- container rebuild: block0 re-scramble + OE checksum ---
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
        "version": "v1.0.21",
        "feature": "XPAN 65:24 menu selectable (validator stage2a + stills rule stage2e)",
        "base": {"file": BASE_FW.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "patches": [
            {"decoded_body_offset": hex(o), "before": old.hex(), "after": n.hex(), "label": lbl}
            for o, n, old, lbl in edits
        ],
    }
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"base   : {BASE_FW.name}")
    print(f"edits  : {len(edits)} ({sum(len(n) for _, n, _, _ in edits)} bytes)")
    print(f"sha256 : {sha256(bytes(out))}")
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


if __name__ == "__main__":
    main()
