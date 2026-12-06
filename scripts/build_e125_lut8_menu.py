#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.29: eight selectable in-camera LUTs in E125's native picture-mode menu.

Lineage: v1.0.15 (real-camera accepted Stage13 base) -> v1.0.18 (8-record
engine, emulator verified) -> THIS build.  No section-table change, no unsafe
gap use; all writes are inside sections the camera actually loads.

What this adds on top of v1.0.18:
  * eight LUT names in the Stage13 cave (+0x200..), replacing the six-name set;
  * descriptor entries 0..7 of all four picture-mode tables relabelled to the
    eight LUT names (entries 6/7 were other picture-mode rows and are
    intentionally repurposed -- they are lost in this experimental build);
  * eight records: six from the published recipe library, Kodachrome64 from
    the calibrated recipe, and CineStill 800T from a test fit of the user's
    Leica_M9_STD_33_Rec709.cube (see fit_cube_look.py).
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
NAMES_OFF = 0x200
TABLE_OFF = 0x300
E125_TABLES = (0x126B4F8, 0x126E518, 0x1278FB0, 0x127C048)

BASE = ROOT / "firmware/E125_v1.0.18_LUT8_ENGINE.BIN"
BASE15 = ROOT / "firmware/E125_v1.0.15_STAGE13_LOOK.BIN"
OUT = ROOT / "firmware/E125_v1.0.29_LUT8_MENU.BIN"
PJ = ROOT / "patches/E125_v1.0.29_LUT8_MENU.patch.json"
CUBE = Path("F:/Downloads/QQ/Leica_M9_STD_33_Rec709.cube")

# slot -> recipe name; the first six are approximations of the EM13 curated pack
# using the recipe library shipped with this project.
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

    # lineage: v1.0.18's own patch json must point at v1.0.15
    p18 = json.loads((ROOT / "patches/E125_v1.0.18_LUT8_ENGINE.patch.json").read_text())
    check(p18["base"]["file"] == BASE15.name, "v1.0.18 base is not v1.0.15")
    check(sha256(raw) == p18["output"]["sha256"], "v1.0.18 firmware SHA mismatch")

    edits = []

    def add(off, new, label, old=None):
        new = bytes(new)
        old = bytes(body[off:off + len(new)]) if old is None else bytes(old)
        edits.append((off, new, old, label))

    # --- 1. eight names ---
    names = b""
    name_offs = []
    for label, _ in SLOTS:
        name_offs.append(NAMES_OFF + len(names))
        enc = label.encode("ascii") + b"\x00"
        check(len(enc) <= 20, f"name too long: {label}")
        names += enc
    check(len(names) <= TABLE_OFF - NAMES_OFF, "names overlap record table")
    for off, n, label in [(CAVE + NAMES_OFF, len(names), "8 LUT names")]:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    add(CAVE + NAMES_OFF, names, "8 LUT menu names")

    # --- 2. eight records ---
    recipes = json.loads((ROOT / "upstream/film_recipes.json").read_text(encoding="utf-8"))["looks"]
    fitted = fit_look(str(CUBE))
    table = bytearray(8 * 0x3C)
    for k, (label, recipe) in enumerate(SLOTS):
        look = fitted if recipe is None else recipes[recipe]
        rec = encode(look)
        struct.pack_into("<24h", table, k * 0x3C, *rec)
        table[k * 0x3C + 48:(k + 1) * 0x3C] = b"\xff" * 0xC
    check(bool(check_loaded(ranges, CAVE + TABLE_OFF, len(table), "8 records")),
          "record table not loaded")
    add(CAVE + TABLE_OFF, table, "8 LUT records (slot8 = .cube test fit)")

    # --- 3. relabel 8 picture-mode descriptor entries in all four tables ---
    for t in E125_TABLES:
        for k in range(8):
            eoff = t + k * 12
            kind, sid = struct.unpack_from("<HH", body, eoff)
            check(kind in (1, 4, 5, 6), f"table {t:#x} entry {k}: unexpected kind {kind}")
            if k < 6:
                value = body[eoff + 8:eoff + 12]       # keep original mode value
            else:
                value = struct.pack("<i", k)           # entries 6/7 -> modes 6/7
            new = struct.pack("<HH", 1, 0x001B) + \
                  struct.pack("<I", CAVE_VA + name_offs[k]) + value
            add(eoff, new, f"table {t:#x} entry {k} -> LUT {k + 1}")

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
        "version": "v1.0.29",
        "feature": "eight selectable in-camera LUTs in native picture-mode menu",
        "base": {"file": BASE.name, "sha256": sha256(raw),
                 "lineage": "v1.0.15 -> v1.0.18 engine -> v1.0.29 menu"},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "slots": [{"name": n, "recipe": r} for n, r in SLOTS],
        "cube_fit": {"file": str(CUBE), "sha256": sha256(CUBE.read_bytes()),
                     "look": fitted},
        "risk": ("Entries 6/7 of the four picture-mode descriptor tables are "
                 "repurposed from other picture-mode rows; those two original "
                 "rows are lost. Values 6/7 are used directly and may be "
                 "rejected by a settings validator on real hardware."),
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
