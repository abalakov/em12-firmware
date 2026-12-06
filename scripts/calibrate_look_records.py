#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Derive Stage13 LOOK record 6/7 from the published film-recipe data.

The official E-M1X Stage13 blob (upstream/stage13_v2400.json) contains six
real 24-i16 records named Astia / Portra 400 / Classic Neg / Eterna /
Polaroid / Cross Proc.  Cross-checking those six records against
upstream/film_recipes.json (a subset of db_firmware/library.json) revealed a
deterministic encoding:

    record[2*j]     = -1000 * hue[perm[j]]
    record[2*j + 1] =    25 * light[perm[j]]
    perm = [0, 2, 4, 6, 8, 10, 1, 3, 5, 7, 9, 11]

Verification status:
    hue   6/6 records byte-exact
    light 4/6 records byte-exact (Classic Neg / Eterna differ by 1-3 steps,
          most likely recipe-library revisions after Stage13 was built)

So record 6/7 are CALCULATED, not invented: take the published Velvia and
Kodachrome64 recipes and encode them with the same formula.  The residual
uncertainty is limited to the light term (same class as the 2/6 mismatch
above) and still needs real-camera confirmation.
"""
import json
import struct
import sys

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

RECIPES = ROOT / "upstream" / "film_recipes.json"
S13 = ROOT / "upstream" / "stage13_v2400.json"
BASE_NAMES = ["Astia", "Portra 400", "Classic Neg", "Eterna", "Polaroid", "Cross Proc."]
NEW_NAMES = ["Velvia", "Kodachrome64"]
PERM = [0, 2, 4, 6, 8, 10, 1, 3, 5, 7, 9, 11]
CAVE = 0xB49E0


def load_recipes():
    return json.load(open(RECIPES, encoding="utf-8"))["looks"]


def official_records():
    """Six real records from the E-M1X Stage13 patch manifest."""
    doc = json.load(open(S13, encoding="utf-8"))
    buf = bytearray(b"\xff" * 0x400)
    for p in doc["patches"]:
        off = int(p["offset"], 16)
        data = bytes.fromhex(p["data"])
        rel = off - CAVE
        for i, b in enumerate(data):
            if 0 <= rel + i < len(buf):
                buf[rel + i] = b
    return [struct.unpack_from("<24h", buf, 0x94 + k * 0x3C) for k in range(6)]


def encode(look):
    """Encode one recipe into the 24-i16 Stage13 record."""
    out = []
    for j, s in enumerate(PERM):
        out += [-1000 * look["hue"][s], 25 * look["light"][s]]
    return tuple(out)


def audit(recipes, official):
    """Print the encoding cross-check; return (hue_exact, light_exact)."""
    hue_ok = light_ok = 0
    for name, rec in zip(BASE_NAMES, official):
        want = encode(recipes[name])
        h = sum(rec[2 * j] == want[2 * j] for j in range(12))
        l = sum(rec[2 * j + 1] == want[2 * j + 1] for j in range(12))
        hue_ok += h
        light_ok += l
        print(f"  {name:12s} hue {h:2d}/12  light {l:2d}/12")
    print(f"  TOTAL hue {hue_ok}/72  light {light_ok}/72")
    return hue_ok, light_ok


def main():
    recipes = load_recipes()
    official = official_records()
    print("Encoding cross-check against the six official E-M1X records:")
    hue_ok, light_ok = audit(recipes, official)
    assert hue_ok == 72, "hue encoding is not exact"
    assert light_ok >= 60, "light encoding deviates too much to trust"

    records = {name: encode(recipes[name]) for name in NEW_NAMES}
    print()
    for name, rec in records.items():
        print(f"{name}:")
        print(f"  hue    {recipes[name]['hue']}")
        print(f"  light  {recipes[name]['light']}")
        print(f"  record {list(rec)}")
        print(f"  hex48  {struct.pack('<24h', *rec).hex()}")

    out = ROOT / "patches" / "look_records_calibrated.json"
    json.dump({
        "format": "e125-look-record-calibration/1",
        "encoding": "record[2j]=-1000*hue[perm[j]], record[2j+1]=25*light[perm[j]]",
        "perm": PERM,
        "source": "upstream/film_recipes.json (subset of db_firmware/library.json)",
        "cross_check": {"hue_exact": f"{hue_ok}/72", "light_exact": f"{light_ok}/72"},
        "records": {n: struct.pack("<24h", *r).hex() for n, r in records.items()},
    }, open(out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"\nwrote {out}")


def calibrated(name):
    """Public API for the firmware builder: return (24 i16) for a new look."""
    return encode(load_recipes()[name])


if __name__ == "__main__":
    main()
