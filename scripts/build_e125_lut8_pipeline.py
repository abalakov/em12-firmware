#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.34: connect the v1.0.29 8-slot record table + .cube pipeline
into the v1.0.33 UI firmware (H1 Custom LUT row + Q-LUT button-function entry).

Two independent lines existed before this build:

  * UI line   v1.0.32/33: H1 setup row + Q-LUT button-function entry, but the
              Stage13 engine is still the STOCK 6-slot engine
              (ptr@+0x83 -> +0x94, LUT=[1,2,3,5,0,4,0,0]).
  * Data line v1.0.18/29: 8-slot engine (ptr -> +0x300, LUT=[1,2,3,5,0,4,6,7])
              and eight 24-i16 records, slot 8 fitted from the user's .cube,
              but exposed through the PICTURE MODE menu (which the user asked
              us NOT to use).

This build merges them WITHOUT touching the picture-mode descriptor tables:

  * engine 8-slot:  ptr@+0x83 -> CAVE+0x300 ; LUT@+0x8C = [1,2,3,5,0,4,6,7]
  * 8 records @ CAVE+0x300 (0x1E0 B), regenerated from SLOTS and byte-matched
    against v1.0.29 to prove the .cube pipeline is connected verbatim.
  * 8 LUT names @ CAVE+0x600 (NEW location).  v1.0.29 put them at +0x200,
    overwriting the stock six names that the picture-mode tables still point
    at in v1.0.33; moving them to +0x600 keeps the stock picture-mode menu
    intact.
  * H1 row + Q-LUT rows/strings from v1.0.33 are left byte-for-byte intact.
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
from calibrate_look_records import encode  # noqa: E402
from fit_cube_look import fit_look  # noqa: E402

IB = 0x60021020
CAVE = 0x12C58A4
CAVE_VA = IB + CAVE
TABLE_OFF = 0x300          # 8-record table (engine ptr target)
NAMES_OFF = 0x600          # 8 LUT names (new; stock six stay at +0x200)
LUT_OFF = 0x8C
PTR_OFF = 0x83
NEW_LUT = bytes([1, 2, 3, 5, 0, 4, 6, 7])

BASE = ROOT / "firmware/E125_v1.0.33_LUT8_QLUT.BIN"
SRC29 = ROOT / "firmware/E125_v1.0.29_LUT8_MENU.BIN"
OUT = ROOT / "firmware/E125_v1.0.34_LUT8_PIPELINE.BIN"
PJ = ROOT / "patches/E125_v1.0.34_LUT8_PIPELINE.patch.json"
CUBE = Path("F:/Downloads/QQ/Leica_M9_STD_33_Rec709.cube")

SLOTS = [
    ("ClassicChrome", "Astia"),
    ("ClassicNeg", "Classic Neg"),
    ("RicohNeg", "Eterna"),
    ("RicohPos", "Velvia"),
    ("Portra400", "Portra 400"),
    ("Gold200", "Polaroid"),
    ("Kodachrome64", "Kodachrome64"),
    ("CineStill800T", None),       # fitted from the supplied .cube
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

    # --- sanity: base is v1.0.33 UI on the STOCK 6-slot engine ---
    check(struct.unpack_from("<I", body, CAVE + PTR_OFF)[0] == CAVE_VA + 0x94,
          "base engine ptr is not stock +0x94 (v1.0.33 expected)")
    check(bytes(body[CAVE + LUT_OFF:CAVE + LUT_OFF + 8]) == bytes([1, 2, 3, 5, 0, 4, 0, 0]),
          "base LUT is not stock")
    k, sid, ptr, val = struct.unpack_from("<HHII", body, 0x122CF00 + 11 * 12)
    check((k, sid) == (1, 0x1B), "base is not v1.0.32 H1 build")
    check(body[CAVE + 0x500:CAVE + 0x50B] == b"Custom LUT\x00", "H1 label missing")
    check(body[CAVE + 0x55C:CAVE + 0x562] == b"Q-LUT\x00", "Q-LUT badge missing")

    # --- sanity: target caves are free ---
    for off, n in [(CAVE + TABLE_OFF, 0x1E0), (CAVE + NAMES_OFF, 0x60)]:
        check(set(body[off:off + n]) == {0xFF}, f"cave {off:#x}+{n} not free")

    # --- 1. engine: 8-slot ptr + LUT ---
    add(CAVE + PTR_OFF, struct.pack("<I", CAVE_VA + TABLE_OFF),
        "engine record-table ptr -> +0x300 (8 slots)")
    add(CAVE + LUT_OFF, NEW_LUT, "mode->record LUT [1,2,3,5,0,4,6,7]")

    # --- 2. eight records, regenerated from the same recipe/.cube pipeline ---
    recipes = json.loads((ROOT / "upstream/film_recipes.json").read_text(encoding="utf-8"))["looks"]
    fitted = fit_look(str(CUBE))
    table = bytearray(8 * 0x3C)
    for k, (label, recipe) in enumerate(SLOTS):
        look = fitted if recipe is None else recipes[recipe]
        rec = encode(look)
        struct.pack_into("<24h", table, k * 0x3C, *rec)
        table[k * 0x3C + 48:(k + 1) * 0x3C] = b"\xff" * 0xC

    # byte-exact cross-check against v1.0.29's record table: proves this build
    # carries the SAME data line, not a hand-made approximation.
    b29body = descramble(parse_blocks(SRC29.read_bytes())[0]["body"])
    want29 = bytes(b29body[CAVE + TABLE_OFF:CAVE + TABLE_OFF + 0x1E0])
    check(bytes(table) == want29, "regenerated 8-record table != v1.0.29 table")
    add(CAVE + TABLE_OFF, table, "8 LUT records (slot8 = .cube fit, = v1.0.29)")

    # --- 3. eight names at +0x600 (stock six at +0x200 untouched) ---
    names = b""
    for label, _ in SLOTS:
        enc = label.encode("ascii") + b"\x00"
        check(len(enc) <= 20, f"name too long: {label}")
        names += enc
    names += b"\xff" * (0x60 - len(names))
    add(CAVE + NAMES_OFF, names, "8 LUT names at +0x600 (stock names kept)")

    # --- section gate / overlap ---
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
        "version": "v1.0.34",
        "feature": "8-slot record table + .cube pipeline merged into H1/Q-LUT UI",
        "base": {"file": BASE.name, "sha256": sha256(raw),
                 "lineage": "v1.0.33 UI + v1.0.18 engine + v1.0.29 record table"},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "engine": {"ptr": hex(CAVE_VA + TABLE_OFF), "lut": list(NEW_LUT)},
        "slots": [{"name": n, "recipe": r} for n, r in SLOTS],
        "cube_fit": {"file": str(CUBE), "sha256": sha256(CUBE.read_bytes()),
                     "look": fitted},
        "record_table_match": f"v1.0.29 byte-exact ({sha256(bytes(table))[:16]})",
        "scope_note": ("Picture-mode descriptor tables untouched; stock six "
                       "names at +0x200 kept; 8 LUT names moved to +0x600. "
                       "This is the DATA pipeline; H1/Q-LUT button-to-mode "
                       "trigger hook is still a separate later step."),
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
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


if __name__ == "__main__":
    main()
