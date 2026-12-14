# -*- coding: utf-8 -*-
"""Build E125 v1.0.30: v1.0.15 Stage13 LOOK with the focus-stacking gate reverted.

Root cause investigated 2026-12-06:
  v1.0.15 carried one AF/lens-gate patch inherited from E-M1X Stage13:
    body 0x635A2A: c9 04 (bne) -> cb cb (nop nop)
  Disassembly shows this is the focus-STACKING capability gate:
    clr d2; call exclusion_list; cmp 0,d0; bne fail
    call mag_cng_flag_reader; cmp 1,d0; bne fail; mov 1,d2
  The patch forces d2=1 when the lens does not report the MAG_CNG flag,
  i.e. it un-greys focus stacking on unsupported lenses.  It is the only
  change in v1.0.15 that can influence lens/AF capability gating.

This build restores the stock conditional branch at 0x635A2A while keeping
all six LOOK descriptor changes, the Stage13 wrapper and the video-limit
unlock.  Net change vs v1.0.15: 2 data bytes + the block-0 tail checksum.
"""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402

BASE = ROOT / "firmware" / "EM12_v1.0.15.BIN"
OUT = ROOT / "firmware" / "E125_v1.0.30_FOCUS_SAFE.BIN"
PJ = ROOT / "patches" / "E125_v1.0.30_FOCUS_SAFE.patch.json"
GATE = 0x635A2A
OLD = bytes.fromhex("cbcb")
NEW = bytes.fromhex("c904")


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def main():
    raw = bytearray(open(BASE, "rb").read())
    blocks = parse_blocks(bytes(raw))
    b0 = blocks[0]
    plain = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])

    assert plain[GATE:GATE + 2] == OLD, \
        f"unexpected gate bytes: {plain[GATE:GATE+2].hex()}"
    plain[GATE:GATE + 2] = NEW

    new_head = bytearray(b0["head"])
    new_tail = bytearray(b0["tail"])
    h = bytearray(new_head)
    h[0x1C:0x20] = b"\x00" * 4
    ck = (-(sum32(bytes(h)) + sum32(bytes(plain)) + sum32(bytes(new_tail[:0x1C]) +
          bytes(new_tail[0x20:])))) & 0xFFFFFFFF
    new_tail[0x1C:0x20] = struct.pack("<I", ck)

    enc = scramble(bytes(plain)) if b0["flags"] else bytes(plain)
    out = bytearray()
    for i, blk in enumerate(blocks):
        out += bytes(new_head) + enc + bytes(new_tail) if i == 0 else \
            blk["head"] + blk["body"] + blk["tail"]
    assert len(out) == len(raw)

    chk = parse_blocks(bytes(out))[0]
    ch = bytearray(chk["head"])
    ch[0x1C:0x20] = b"\x00" * 4
    cb = descramble(chk["body"]) if chk["flags"] else chk["body"]
    total = (sum32(bytes(ch)) + sum32(cb) + sum32(chk["tail"])) & 0xFFFFFFFF
    assert total == 0, f"checksum verify failed: {total:08X}"

    os.makedirs(str(OUT.parent), exist_ok=True)
    open(OUT, "wb").write(out)
    print(f"base   : {BASE.name}  sha256 {sha256(bytes(raw))}")
    print(f"output : {OUT.name}  sha256 {sha256(bytes(out))}")
    print(f"size   : {len(out):,} bytes")
    print(f"gate   : 0x{GATE:08X} {OLD.hex()} -> {NEW.hex()} (focus stacking check restored)")
    print(f"checksum: 0x{total:08X} OK")

    pj = {
        "format": "e125-fw-byte-patches/1",
        "profile": "E125 v1.0.30 focus-safe (v1.0.15 minus FCS whitelist bypass)",
        "base": {"file": BASE.name, "sha256": sha256(bytes(raw))},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "block": 0,
        "changed_bytes": 2,
        "patches": [{
            "offset": f"0x{GATE:08X}",
            "data": NEW.hex(),
            "note": "restore focus-stacking lens-flag check (cbcb nop nop -> c904 bne)"
        }],
    }
    json.dump(pj, open(PJ, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"patch json: {PJ.name}")


if __name__ == "__main__":
    main()
