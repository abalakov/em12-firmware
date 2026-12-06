#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.28: fix the volume cache slot so the play chain actually fires.

Root cause (found by live call-trace on v1.0.27, 2026-12-06):
  producer @0x60257590 gates on two property keys:
    key 0x401 (sound on) - read via getter 0x60258390
    key 0x33E (volume)   - must be 1..5, else silent exit @0x60257617
  getter 0x60258390 uses an 8-byte-per-key cache at 0x6025A670:
    key 0x401 -> {valid@+0x00, value@+0x04} = body 0x239650 / 0x239654
    key 0x33E -> {valid@+0x08, value@+0x0C} = body 0x239658 / 0x23965C
  v1.0.27 wrote value=3 into the VALID slot of 0x33E (0x239658=3) and left
  its value slot 0x23965C=0.  valid!=1 => getter falls through to prop_get,
  which on E125 returns the native property 50 (0x32) > 5 => silent exit.
  Live call-trace proved: injecting {0x6025A678=1, 0x6025A67C=3} makes
  producer reach the real native play call @0x6025760A (with memset,
  S-RELSEQ shooting phase, obs-tsnd audio stubs firing).

Fix: swap to the correct slots -> 0x239658=1 (valid), 0x23965C=3 (volume).
Only 2 byte-patches on top of v1.0.27; block0 OE checksum recomputed.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402

BASE = ROOT / "firmware/E125_v1.0.27_SHUTTER_AUTO.BIN"
OUT = ROOT / "firmware/E125_v1.0.28_SHUTTER_FIX.BIN"
PJ = ROOT / "patches/E125_v1.0.28_SHUTTER_FIX.patch.json"

EDITS = [
    (0x239658, bytes.fromhex("03000000"), struct.pack("<I", 1), "volume key 0x33E valid=1"),
    (0x23965C, bytes.fromhex("00000000"), struct.pack("<I", 3), "volume key 0x33E value=3"),
]


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def check(c, m):
    if not c:
        raise SystemExit(f"FAIL: {m}")


def main():
    raw = BASE.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])

    applied = []
    for off, before, after, label in EDITS:
        check(body[off:off + len(before)] == before,
              f"{label}: unexpected bytes at {off:#x}: {body[off:off+len(before)].hex()}")
        body[off:off + len(after)] = after
        applied.append({
            "decoded_body_offset": hex(off),
            "before": before.hex(),
            "after": after.hex(),
            "label": label,
        })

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
        "version": "v1.0.28",
        "feature": "fix volume cache slot so shutter-sound play chain fires",
        "base": {"file": BASE.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(out), "size": len(out)},
        "patches": applied,
        "root_cause": (
            "v1.0.27 wrote volume=3 into the 0x33E cache VALID slot (0x239658) "
            "and left its VALUE slot (0x23965C)=0; getter then fell through to "
            "prop_get which returns 50 on E125, exceeding the 1..5 gate."
        ),
    }
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUT.name} sha256={sha256(out)}")
    for e in applied:
        print(f"  {e['decoded_body_offset']} {e['before']} -> {e['after']}  {e['label']}")


if __name__ == "__main__":
    main()
