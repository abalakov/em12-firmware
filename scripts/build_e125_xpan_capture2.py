#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.23: crop the actual captured photo to 65:24.

Real-camera v1.0.22 feedback (PC060045.JPG, 2026-12-06 13:33):
  * LV / display is NOT stretched any more  -> v1.0.22's u16whcode edit drives DISPLAY.
  * captured JPG is still 4544x3888 (stock 7:6) and stretched -> a DIFFERENT table
    drives CAPTURE output.

Full-body scan for the exact stock 7:6 pair (4544,3888) found, besides the
u16whcode tables already handled in v1.0.22, TWO independent output-size tables
whose id7 item is 4544x3888:

  * 0xB17458 (VA 0x60B38478): stride-8  {u16 w, u16 h, u16 id, u16 0}
  * 0xB96278 (VA 0x60BB7298): stride-12 {u32 w, u32 h, u32 id} mirror

Panorama is aspect value 6 == row5 == id7 (E125 ids start at 2).  Both tables
are left at stock 4544x3888 in v1.0.22, which is why the photo came out as a
stretched 7:6 frame.  This build rewrites BOTH id7 items to 5184x1920 (65:24),
leaving the id field intact so the aspect->row mapping is unchanged.

Built on v1.0.22 (display tables, validator, stills rule, geometry, LV boxes).
SCP quick-bar, screen pixel-size readout, AF target lists and playback ratio
(E139 stages 5-17) are still NOT ported.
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
BASE_FW = ROOT / "firmware/E125_v1.0.22_XPAN_CAPTURE.BIN"
OUT = ROOT / "firmware/E125_v1.0.23_XPAN_CAPTURE2.BIN"
PJ = ROOT / "patches/E125_v1.0.23_XPAN_CAPTURE2.patch.json"

STOCK_W, STOCK_H = 4544, 3888
CAP_W, CAP_H = 5184, 1920
# (offset, format, expected old bytes)
ITEMS = [
    (0xB17458, "<HHHH", struct.pack("<HHHH", 4544, 3888, 7, 0),
     struct.pack("<HHHH", CAP_W, CAP_H, 7, 0), "stride8 output table id7"),
    (0xB96278, "<II", struct.pack("<II", 4544, 3888),
     struct.pack("<II", CAP_W, CAP_H), "u32 mirror output table id7 w/h"),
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

    for off, fmt, old, new, label in ITEMS:
        cur = bytes(body[off:off + len(old)])
        check(cur == old, f"{label} @{off:#x}: {cur.hex()} != {old.hex()}")
        edits.append((off, new, old, label))

    # section gate + overlap
    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)

    for off, new, old, label in edits:
        body[off:off + len(new)] = new

    # container rebuild: block0 re-scramble + OE checksum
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
        "version": "v1.0.23",
        "feature": "XPAN 65:24 real capture crop (stride8 + u32 mirror output tables id7)",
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
    for o, n, old, lbl in edits:
        print(f"  {lbl}: {old.hex()} -> {n.hex()}")
    print(f"sha256 : {sha256(bytes(out))}")
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


if __name__ == "__main__":
    main()
