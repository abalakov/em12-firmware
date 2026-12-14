#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.38 — revert the focus-stacking capability gate bypass.

Background
----------
v1.0.15 (and every LUT build derived from it, incl. v1.0.36/37) carries one
patch inherited from the E-M1X Stage13 port:

    body 0x635A2A:  c9 04 (bne +4)  ->  cb cb (nop nop)

This is the focus-stacking / depth-composite capability gate.  The nop pair
forces the lens MAG_CNG flag check to be skipped, so unsupported lenses are
reported as "focus stacking available".  That verdict feeds the shared lens
capability state; the report from v1.0.30 argued this state is persisted on
shutdown and restored on boot, which matches the observed symptom
"first boot fine -> pump after power-cycle".

v1.0.30 already tried reverting this byte but that A/B was confounded by a
simultaneous focus-mode change (model1 -> S-AF).  The user has now confirmed
the focus mode was never changed, so a clean revert is worth testing.

This build = v1.0.37 with ONLY this one gate reverted.  All LUT engine data,
8 record tables, H1 "Custom LUT" placement and the 0x6F picture-mode binding
are byte-for-byte preserved.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


BASE = ROOT / "firmware" / "E125_v1.0.37_LUT8_H1_FIX.BIN"
OUT = ROOT / "firmware" / "E125_v1.0.38_FOCUS_GATE_REVERT.BIN"
PATCH_OUT = ROOT / "patches" / "E125_v1.0.38_FOCUS_GATE_REVERT.patch.json"
GATE = 0x635A2A


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def check(cond, msg):
    if not cond:
        raise SystemExit("FAIL: " + msg)


def main():
    raw = BASE.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])

    check(bytes(body[GATE:GATE + 2]) == bytes([0xCB, 0xCB]),
          "gate bytes not cbcb: " + bytes(body[GATE:GATE + 2]).hex())
    body[GATE:GATE + 2] = bytes([0xC9, 0x04])

    # OE container rebuild: zero head[0x1C] and tail[0x1C], sum must be 0.
    new_head = bytearray(b0["head"])
    new_tail = bytearray(b0["tail"])
    hz = bytearray(new_head); hz[0x1C:0x20] = b"\x00" * 4
    tz = bytearray(new_tail); tz[0x1C:0x20] = b"\x00" * 4
    ck = (-(sum32(bytes(hz)) + sum32(bytes(body)) + sum32(bytes(tz)))) & 0xFFFFFFFF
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
    check(cb[GATE:GATE + 2] == bytes([0xC9, 0x04]), "gate revert did not stick")
    # LUT/H1/0x6F changes all preserved
    check(cb[0x12C5907:0x12C590A] == bytes([0x2C, 0x6F, 0x00]), "0x6F binding lost")
    check(list(cb[0x12C5930:0x12C5938]) == [1, 2, 3, 5, 0, 4, 6, 7], "LUT table lost")
    check(struct.unpack_from("<HH", cb, 0x1211C0C) == (1, 0x1B), "H1 Custom LUT lost")

    OUT.write_bytes(out)
    pj = {
        "format": "e125-fw-byte-patches/1",
        "version": "v1.0.38",
        "feature": "revert focus-stacking capability gate bypass to stock (cbcb -> c904)",
        "base": {"file": BASE.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "patches": [{
            "decoded_body_offset": hex(GATE),
            "before": "cbcb", "after": "c904",
            "label": "focus stacking capability gate: nop nop -> bne +4 (stock)",
        }],
        "note": "diagnostic candidate; all LUT engine/UI changes preserved",
    }
    PATCH_OUT.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print("built", OUT.name, sha256(bytes(out))[:16])
    print("patch", PATCH_OUT.name, "2 bytes @", hex(GATE))
    print("LUT engine / H1 / 0x6F binding: preserved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
