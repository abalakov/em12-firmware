#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.0.36 — bind the 8-slot LUT look to the real Picture Mode setting.

Discovery (2026-12-06, exec trace of a real Picture Mode switch):
  - selecting a picture mode writes setting id 0x6F (111), NOT 0xD3;
  - afterwards the firmware reads 0x6F through the property getter 5 times;
  - 0xD3 (what the Stage13 helper reads) is read 0 times -> not the E125 id.

The Stage13 helper's mode source is `mov 0xD3,d0` (2c d3 00).  Changing that
single immediate byte to 0x6F makes the engine read the real picture-mode
setting, so switching Vivid/Natural/Custom in the stock menu drives the look.
Everything else (8-record engine, record tables, H1/Q-LUT UI) is inherited
byte-for-byte from v1.0.34.

One byte changes.  The v1.0.35 state-byte hook is intentionally NOT included:
this build binds look to the stock menu, per the chosen route.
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

BASE = ROOT / "firmware" / "E125_v1.0.34_LUT8_PIPELINE.BIN"
OUT = ROOT / "firmware" / "E125_v1.0.36_LUT8_EVENTBIND.BIN"
PATCH_OUT = ROOT / "patches" / "E125_v1.0.36_LUT8_EVENTBIND.patch.json"
CAVE = 0x12C58A4
HELPER_ID_OFF = CAVE + 0x64  # the 0xd3 immediate in `mov 0xd3,d0` at CAVE+0x62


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

    old = body[HELPER_ID_OFF]
    check(old == 0xD3, f"expected 0xD3 at helper id byte, got {old:#x}")
    body[HELPER_ID_OFF] = 0x6F

    h = bytes(body[CAVE + 0x60:CAVE + 0x68])
    check(h[3:6] == bytes([0x2C, 0x6F, 0x00]), "helper id patch bytes wrong: " + h.hex())

    # container rebuild (same math as build_e125_lut8_trigger.py)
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

    OUT.write_bytes(out)
    pj = {
        "format": "e125-fw-byte-patches/1",
        "version": "v1.0.36",
        "feature": "bind 8-slot LUT look to real picture-mode setting 0x6F (helper id 0xD3 -> 0x6F)",
        "base": {"file": BASE.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "discovery": {
            "setting_written_on_picture_mode_ok": "0x6F (111)",
            "getter_reads_after_switch": "0x6F x5, 0xD3 x0",
            "nav_path": "menu,right,down,right",
        },
        "patches": [{
            "decoded_body_offset": hex(HELPER_ID_OFF),
            "before": "d3", "after": "6f",
            "label": "Stage13 helper: mov 0xD3,d0 -> mov 0x6F,d0",
        }],
    }
    PATCH_OUT.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print("built", OUT.name, sha256(bytes(out))[:16])
    print("patch", PATCH_OUT.name, "1 byte @", hex(HELPER_ID_OFF))
    return 0


if __name__ == "__main__":
    sys.exit(main())
