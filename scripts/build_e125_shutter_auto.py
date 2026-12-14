#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.27: shutter sound default-ON, no menu needed.

Why: v1.0.26 injected the Electronic Shutter Sound / Shutter Volume menu
items and all their hooks are live in RAM, but the upstream candidate marks
E-M1 II 3.7 as unsupported and the menu page is evidently not rendered on
the real body (user reports the option cannot be found).  The config state
is also all-zero (Off), so even if reached, playback would not start.

This build starts from v1.0.26 and:
  1. Sets the menu config cache to "sound ON (2), volume 3" directly.
  2. Converts the play_wrapper key-0x2fa native gate from beq to bra, so
     playback does not depend on a native property that is absent on E125.

Only 4 byte patches on top of v1.0.26; block0 OE checksum recomputed.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402

IB = 0x60021020
BASE = ROOT / "firmware/E125_v1.0.26_SHUTTER_SAFE.BIN"
OUT = ROOT / "firmware/E125_v1.0.27_SHUTTER_AUTO.BIN"
PJ = ROOT / "patches/E125_v1.0.27_SHUTTER_AUTO.patch.json"

# (body offset, before, after, label)
EDITS = [
    (0x239650, bytes.fromhex("00000000"), struct.pack("<I", 1), "config valid flag = 1"),
    (0x239654, bytes.fromhex("00000000"), struct.pack("<I", 2), "shutter sound key 0x401 = 2 (ON)"),
    (0x239658, bytes.fromhex("00000000"), struct.pack("<I", 3), "volume key 0x33e = 3"),
    (0x236F8C, bytes.fromhex("c8"), bytes.fromhex("ca"), "play gate 0x2fa beq -> bra"),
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
        "version": "v1.0.27",
        "feature": "shutter sound default-ON without menu (E-M1 II unsupported-body workaround)",
        "base": {"file": BASE.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(out), "size": len(out)},
        "patches": applied,
        "notes": [
            "Upstream em1ii-3.7 is DEVICE_TEST_CANDIDATE, physical_camera_verified=false;",
            "the E-M1 II is explicitly excluded from electronic shutter sound support.",
            "Menu page not observed on the real body; config is forced ON instead.",
        ],
    }
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUT.name} sha256={sha256(out)}")
    print(f"patches: {len(applied)}")
    for e in applied:
        print(f"  {e['decoded_body_offset']} {e['before']} -> {e['after']}  {e['label']}")


if __name__ == "__main__":
    main()
