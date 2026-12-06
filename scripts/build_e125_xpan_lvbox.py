#!/usr/bin/env python3
"""Build v1.0.20: XPAN 65:24 live-view/viewfinder framing boxes on E125.

Based on v1.0.17 (XPAN geometry). Ports upstream E-M1-III `panorama` stage4's
8 hard-coded LV/playback box switches to E125.

Finding: E125 stores the same 8 LV box jump tables as E139 (11 u32 entries,
case code byte-identical), but the table is rotated by 6: E139's aspect-6
(7:6, `mov 560`) case is E125's jt[0].  Aspect id 6 (now 65:24 in v1.0.17)
therefore selects jt[0] on E125.  We redirect jt[0] of each table to a small
stub that sets W=640, H=240 (65:24 ≈ 2.708) and jumps to the case tail.

Only the framing boxes are changed: no AF/metering/playback-ratio logic is
touched.  Stubs live in the sec6 code cave at body 0x12C5F00 (verified 0xFF,
inside loaded section, no overlap with Stage13 blob at 0x12C58A4).

Usage: python scripts/build_e125_xpan_lvbox.py
"""
import base64
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
IB = 0x60021020
BASE_FW = ROOT / "firmware/E125_v1.0.17_XPAN65_24_GEOM.BIN"
OUT = ROOT / "firmware/E125_v1.0.20_XPAN_LVBOX.BIN"
PJ = ROOT / "patches/E125_v1.0.20_XPAN_LVBOX.patch.json"

# (jt VA, case0 VA that is the 7:6 entry, tgt VA after original stores,
#  W opcode, W store bytes, H opcode, H store bytes)
# Registers/stores are copied from each case's own stock tail so no encoding
# guesswork: mov imm16,<reg> (2c=d0,2d=d1,2e=d2,2f=d3,24=a0) + store bytes.
LV = [
    (0x60B2F904, 0x608BB76B, 0x608BB798, 0x2C, bytes.fromhex("4228"), 0x2C, bytes.fromhex("422C")),
    (0x60B2F930, 0x608BB97B, 0x608BB9A8, 0x2C, bytes.fromhex("4228"), 0x2C, bytes.fromhex("422C")),
    (0x60B2F95C, 0x608BBD03, 0x608BBD30, 0x2C, bytes.fromhex("4224"), 0x2C, bytes.fromhex("4228")),
    (0x60B32554, 0x608C35F2, 0x608C360F, 0x2F, b"",            0x2E, b""),
    (0x60B32580, 0x608C36E8, 0x608C3705, 0x2F, b"",            0x2E, b""),
    (0x60B3B840, 0x608D2228, 0x608D2245, 0x2D, b"",            0x2C, b""),
    (0x60B3BD80, 0x608D4101, 0x608D411E, 0x2C, b"",            0x2D, b""),
    (0x60B4CEF4, 0x60911F2C, 0x60911F49, 0x24, b"",            0x2F, b""),
]
CAVE = 0x12C5F00          # body offset for the 8 stubs (0x100 bytes, all FF)
W, H = 640, 240


def movi(op, val):
    return bytes([op, val & 0xFF, val >> 8])


def main():
    raw = BASE_FW.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = descramble(b0["body"]) if b0["flags"] else bytearray(b0["body"])
    body = bytearray(body)
    ranges = load_ranges(body)

    edits = []  # (body_off, new_bytes, old_bytes, label)

    # 1) build the 8 stubs in the cave
    cave_va = IB + CAVE
    addr = cave_va
    stub_vas = []
    for i, (jt, case, tgt, wop, wst, hop, hst) in enumerate(LV):
        stub = movi(wop, W) + wst + movi(hop, H) + hst
        dc_off = len(stub)
        # interp.mjs: op 0xdc -> imm = s32(pc+1); K.BRA -> next = pc + imm
        disp = tgt - (addr + dc_off)
        stub += bytes([0xDC]) + struct.pack("<i", disp)
        check(len(stub) <= 16, f"stub {i} too large")
        va = addr
        stub_vas.append(va)
        off = va - IB
        check(body[off:off + len(stub)] == b"\xff" * len(stub), f"cave not free at {va:#x}")
        check(check_loaded(ranges, off, len(stub), "x"), f"cave not loaded at {va:#x}")
        edits.append((off, stub, b"\xff" * len(stub), f"LV box stub {i} (640x240 -> {tgt:#x})"))
        addr += len(stub)

    # 2) redirect each jt[0] (the 7:6 case entry) to its stub
    for i, ((jt, case, tgt, *_), stub_va) in enumerate(zip(LV, stub_vas)):
        off = jt - IB
        old = struct.pack("<I", case)
        new = struct.pack("<I", stub_va)
        check(bytes(body[off:off + 4]) == old, f"jt[{i}] case mismatch at {jt:#x}")
        check(check_loaded(ranges, off, 4, "x"), f"jt[{i}] not loaded")
        edits.append((off, new, old, f"LV box jt[{i}] case0 -> stub"))

    # 3) apply + overlap check
    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    check_no_overlap(spans)
    for off, new, old, label in edits:
        body[off:off + len(new)] = new

    # 4) write container (block0 re-scramble + OE checksum)
    def sum32(b):
        n = len(b) - len(b) % 4
        return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF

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
        if i == 0:
            out += bytes(new_head) + enc + bytes(new_tail)
        else:
            out += blk["head"] + blk["body"] + blk["tail"]
    check(len(out) == len(raw), "output size changed")
    # self-verify: sum32(head cleared) + sum32(plain body) + sum32(tail) == 0
    chk = parse_blocks(bytes(out))[0]
    ch = bytearray(chk["head"])
    ch[0x1C:0x20] = b"\x00" * 4
    cb = descramble(chk["body"]) if chk["flags"] else chk["body"]
    ok = (sum32(bytes(ch)) + sum32(cb) + sum32(chk["tail"])) & 0xFFFFFFFF
    check(ok == 0, f"block0 checksum failed: 0x{ok:08X}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(out)

    # 5) patch json
    pj = {"base": BASE_FW.name, "version": "v1.0.20", "feature": "XPAN 65:24 LV framing boxes",
          "cave": f"0x{CAVE:X}", "W": W, "H": H,
          "patches": [{"decoded_body_offset": f"0x{o:X}",
                       "before": old.hex(), "after": new.hex(), "label": label}
                      for o, new, old, label in edits]}
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")

    sha = hashlib.sha256(out).hexdigest()
    print(f"base   : {BASE_FW.name}")
    print(f"edits  : {len(edits)} ({sum(len(n) for _,n,_,_ in edits)} bytes)")
    print(f"sha256 : {sha}")
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


def check(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


if __name__ == "__main__":
    main()
