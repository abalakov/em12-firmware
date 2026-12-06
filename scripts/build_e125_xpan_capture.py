#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.22: make the 65:24 Panorama aspect actually CROP the captured image.

Real-camera testing of v1.0.21 (2026-12-06) showed the menu label and validator
work ("全景拍摄" is selectable) but the captured JPG is still 4544x3888 = stock
7:6: v1.0.17 only rewrote the *per-aspect small tables* (SIZE_TABLES) and never
touched E125's real photo-output size tables.

This build ports the E139 stage3/stage4 "u16whcode" table edit onto E125's own
photo-output tables.  A full-camera scan found exactly three 9-row tables of
{u16 w, u16 h, u16 code} with stride 6, row0=4:3 (code 0x0304), row2=16:9
(code 0x0910), row5=id6/7:6 (code 0x0607):

  base 0x4E9CCE (VA 0x6050ACEE): id6 4544x3888 -> 5184x1920
  base 0x51AD42 (VA 0x6053BD62): id6 3920x3360 -> 4480x1648
  base 0x51AF8E (VA 0x6053BFAE): id6 9072x7776 -> 10368x3824

For each, row5 is rewritten using the E139 v5 recipe:
  W = max(row0.w, row2.w), H = round(W*24/65 to multiple of 16), code = 0x1841
  (code = (H<<8)|W, i.e. 65:24; stock 0x0607 = (6<<8)|7 = 7:6).

Built on v1.0.21 (validator + stills rule + geometry + LV boxes).  The SCP
quick-bar mapping and the AF/LV/playback ratio switches (E139 stages 5-17) are
NOT ported: those are a separate, larger job.  This build targets one thing --
make a Panorama shot come out as a genuine 65:24 crop.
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
BASE_FW = ROOT / "firmware/E125_v1.0.21_XPAN_MENU.BIN"
OUT = ROOT / "firmware/E125_v1.0.22_XPAN_CAPTURE.BIN"
PJ = ROOT / "patches/E125_v1.0.22_XPAN_CAPTURE.patch.json"

# u16whcode 9-row tables (base = row0 address, stride 6)
TABLES = (0x4E9CCE, 0x51AD42, 0x51AF8E)
STOCK_CODE_43 = 0x0304   # (4<<8)|3
STOCK_CODE_169 = 0x0910  # (9<<8)|16
STOCK_CODE_76 = 0x0607   # (6<<8)|7
XPAN_CODE = (24 << 8) | 65  # 0x1841 -> (H<<8)|W = 65:24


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

    def add(off, new, label, old=None):
        new = bytes(new)
        old = bytes(body[off:off + len(new)]) if old is None else bytes(old)
        edits.append((off, new, old, label))

    for base in TABLES:
        # verify this is a stock 9-row u16whcode table with a 7:6 row5
        w0, h0, c0 = struct.unpack_from("<3H", body, base)
        w2, h2, c2 = struct.unpack_from("<3H", body, base + 12)
        w5, h5, c5 = struct.unpack_from("<3H", body, base + 30)
        check(c0 == STOCK_CODE_43, f"{base:#x}: row0 code {c0:#x} != 4:3")
        check(c2 == STOCK_CODE_169, f"{base:#x}: row2 code {c2:#x} != 16:9")
        check(c5 == STOCK_CODE_76 and h5 and abs(w5 / h5 - 7 / 6) < 0.035,
              f"{base:#x}: row5 {w5}x{h5} code {c5:#x} != 7:6")
        W = max(w0, w2)
        H = max(16, int(W * 24 / 65 / 16 + 0.5) * 16)
        add(base + 30, struct.pack("<3H", W, H, XPAN_CODE),
            f"capture table {base:#x} id6 {w5}x{h5} 7:6 -> {W}x{H} 65:24")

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
        "version": "v1.0.22",
        "feature": "XPAN 65:24 real capture crop (u16whcode photo-output tables)",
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
