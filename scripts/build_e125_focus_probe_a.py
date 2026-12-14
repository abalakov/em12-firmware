# -*- coding: utf-8 -*-
"""Build E125 v1.0.31 FOCUS_PROBE_A: v1.0.15 with picture-profile count reverted.

Bisection probe (2026-12-06):
  Confirmed by user A/B test on the real body:
    factory (691a8a8e): focus-bracket -> power cycle -> NO lens pumping
    v1.0.15 (02ca95d8): pumping
    v1.0.30 (2f2da3a8, only 0x635A2A reverted): pumping
  Therefore the root cause is in the remaining v1.0.15 patches.  The focus-stacking
  gate (0x635A2A) is exonerated.

  Prime suspect: body 0x4BC710, picture-profile count byte, changed 0x06 -> 0x0B
  by the Stage13 port (copied from E-M1X which has 11 profiles), while E125 only
  has 6 valid descriptor entries.  Focus bracketing persists the selected picture
  mode; on power-up a count of 11 makes the restore walk past entry 5 into
  uninitialised data, which can drive the AF/IS state machine into a bad branch.

  This build reverts ONLY that one byte to the factory value 0x06, keeping all
  six LOOK modes, the Stage13 wrapper/hook and the descriptor tables.  It is a
  DIAGNOSTIC CANDIDATE, not a verified fix: mechanical symptoms must be accepted
  on the real body.  If pumping persists, the next probe reverts the 24 descriptor
  table writes while keeping the wrapper/hook.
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
OUT = ROOT / "firmware" / "E125_v1.0.31_FOCUS_PROBE_A.BIN"
PJ = ROOT / "patches" / "E125_v1.0.31_FOCUS_PROBE_A.patch.json"
CNT = 0x4BC710
OLD = bytes.fromhex("0b")
NEW = bytes.fromhex("06")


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

    assert plain[CNT] == OLD[0], \
        f"unexpected count byte: {plain[CNT]:02x} (expected {OLD.hex()})"
    plain[CNT] = NEW[0]

    new_head = bytearray(b0["head"])
    new_tail = bytearray(b0["tail"])
    h = bytearray(new_head)
    h[0x1C:0x20] = b"\x00" * 4
    ck = (-(sum32(bytes(h)) + sum32(bytes(plain)) +
          sum32(bytes(new_tail[:0x1C]) + bytes(new_tail[0x20:])))) & 0xFFFFFFFF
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
    print(f"count  : 0x{CNT:08X} {OLD.hex()} -> {NEW.hex()} (factory picture-profile count restored)")
    print(f"checksum: 0x{total:08X} OK")

    pj = {
        "format": "e125-fw-byte-patches/1",
        "profile": "E125 v1.0.31 FOCUS_PROBE_A (v1.0.15 minus profile-count bump)",
        "diagnostic": True,
        "base": {"file": BASE.name, "sha256": sha256(bytes(raw))},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "block": 0,
        "changed_bytes": 1,
        "patches": [{
            "offset": f"0x{CNT:08X}",
            "data": NEW.hex(),
            "note": "restore factory picture-profile count 0x06 (Stage13 set 0x0B)"
        }],
    }
    json.dump(pj, open(PJ, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"patch json: {PJ.name}")


if __name__ == "__main__":
    main()
