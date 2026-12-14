#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Approximate one Stage13 12-hue/12-light recipe from a .cube 3D LUT.

The E125 Stage13 record encoding was reverse-engineered in
calibrate_look_records.py:

    record[2j]     = -1000 * hue[perm[j]]
    record[2j + 1] =    25 * light[perm[j]]
    perm = [0, 2, 4, 6, 8, 10, 1, 3, 5, 7, 9, 11]

A .cube has no notion of those 12 hue sectors, so this is a *test fit*:
sample a saturated colour in each sector through the LUT, measure the hue
rotation (~10 degrees per hue step) and the luminance change (~0.05 per
light step), then quantise to the integer steps the recipe format uses.
This is deliberately simple; it is enough to prove the data pipeline works,
not to reproduce the LUT perceptually.
"""
import colorsys
import math
from pathlib import Path

PERM = [0, 2, 4, 6, 8, 10, 1, 3, 5, 7, 9, 11]
SECTORS = 12


def load_cube(path):
    size = None
    table = {}
    with Path(path).open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.upper().startswith("LUT_3D_SIZE"):
                size = int(line.split()[-1])
                continue
            parts = line.split()
            if len(parts) != 3:
                continue
            try:
                rgb = tuple(float(x) for x in parts)
            except ValueError:
                continue
            if len(table) < size ** 3 if size else True:
                table[len(table)] = rgb
    if size is None or len(table) != size ** 3:
        raise ValueError(f"bad .cube: size={size} rows={len(table)}")
    return size, table


def sample(table, size, rgb):
    idx = []
    for c in rgb:
        v = max(0.0, min(1.0, c)) * (size - 1)
        lo = int(math.floor(v))
        hi = min(size - 1, lo + 1)
        idx.append((lo, hi, v - lo))
    (r0, r1, fr), (g0, g1, fg), (b0, b1, fb) = idx
    # .cube indexing: r changes fastest, then g, then b
    def at(r, g, b):
        return table[(b * size + g) * size + r]
    out = []
    for ch in range(3):
        c00 = at(r0, g0, b0)[ch] * (1 - fr) + at(r1, g0, b0)[ch] * fr
        c10 = at(r0, g1, b0)[ch] * (1 - fr) + at(r1, g1, b0)[ch] * fr
        c01 = at(r0, g0, b1)[ch] * (1 - fr) + at(r1, g0, b1)[ch] * fr
        c11 = at(r0, g1, b1)[ch] * (1 - fr) + at(r1, g1, b1)[ch] * fr
        c0 = c00 * (1 - fg) + c10 * fg
        c1 = c01 * (1 - fg) + c11 * fg
        out.append(c0 * (1 - fb) + c1 * fb)
    return tuple(out)


def fit_look(path):
    size, table = load_cube(path)
    hue_steps = [0] * SECTORS
    light_steps = [0] * SECTORS
    for s in range(SECTORS):
        h = (s + 0.5) / SECTORS
        inp = colorsys.hsv_to_rgb(h, 0.75, 0.80)
        out = sample(table, size, inp)
        ih, il, _ = colorsys.rgb_to_hsv(*inp)
        oh, ol, _ = colorsys.rgb_to_hsv(*out)
        dh = ((oh - ih + 0.5) % 1.0 - 0.5) * 360.0
        # hue steps: 1 recipe step ~= 10 degrees; clamp to the format's range
        hue_steps[s] = max(-9, min(9, int(round(dh / 10.0))))
        dl = (0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]) - \
             (0.2126 * inp[0] + 0.7152 * inp[1] + 0.0722 * inp[2])
        light_steps[s] = max(-9, min(9, int(round(dl / 0.05))))
    return {"hue": hue_steps, "light": light_steps,
            "sat": [0] * SECTORS,
            "notes": f"test fit from {Path(path).name} (33^3 .cube)"}


def encode(look):
    out = []
    for j, s in enumerate(PERM):
        out += [-1000 * look["hue"][s], 25 * look["light"][s]]
    return tuple(out)


if __name__ == "__main__":
    import json
    import sys
    src = sys.argv[1] if len(sys.argv) > 1 else \
        "F:/Downloads/QQ/Leica_M9_STD_33_Rec709.cube"
    look = fit_look(src)
    print(json.dumps(look, indent=2))
    print("record", encode(look))
