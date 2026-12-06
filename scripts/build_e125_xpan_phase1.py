#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E125 v1.0.17 — XPAN 65:24 phase-1 geometry port (built on v1.0.15 Stage13).

Upstream E139 `panorama` mod uses 151 edits to repurpose hidden aspect id 6
(stock 7:6) as 65:24.  E125 keeps the same hidden id in its own tables:

  * ratio table  body 0x24d504 (VA 0x6026e524): identical 22-byte u8 table,
    id-6 pair at +12 is 07 06 (7:6).
  * fifteen 9-row (w,h) u16 tables where row 1=4:3, row 3=16:9, row 6=7:6.
  * two 12-byte-entry UI label lists ending in value 10 / string 0x0cbd (17:9).
  * twenty-one icon option lists ending in value 10.

This script rewrites id 6 to 65:24 (width = max(4:3, 16:9) widths, height
rounded down to a multiple of 16), relabels the hidden 17:9 slot as Panorama
(string id 0x00f1, already present in the E125 resource block), and keeps
v1.0.15's Stage13 LOOK patches untouched.

Scope note: this is the *geometry/menu* phase only.  The E139 build also
patches ~130 AF/LV/playback switch sites that have no verified E125 mapping;
those remain for a later phase and must be validated on a real camera.
"""
import hashlib
import json
import os
import struct
import sys

from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

IB = 0x60021020
BASE_FW = str(ROOT / "firmware" / "E125_v1.0.15_STAGE13_LOOK.BIN")
OUT = str(ROOT / "firmware" / "E125_v1.0.17_XPAN65_24_GEOM.BIN")
PJ = str(ROOT / "patches" / "E125_v1.0.17_XPAN65_24_GEOM.patch.json")

RATIO_OFF = 0x24D504          # VA 0x6026E524
RATIO_OLD = bytes([0, 0, 4, 3, 3, 2, 16, 9, 6, 6, 5, 4, 7, 6, 6, 5, 7, 5, 3, 4, 17, 9])
RATIO_NEW = RATIO_OLD[:12] + bytes([65, 24]) + RATIO_OLD[14:]

# exact 9-row (w,h) tables found by signature scan; excluded one random match at
# body 0xf9a5e2 whose 4:3 row was not an exact standard resolution.
SIZE_TABLES = (
    0x1FA190, 0x1FA1C4, 0x1FA1F8,
    0x25F018, 0x25F040, 0x25F068, 0x25F090, 0x25F108, 0x25F130,
    0x25F158, 0x25F180, 0x25F1A8, 0x25F540, 0x25F564, 0x51B030,
)
LABEL_LISTS = (0x122D3C4, 0x128A7D4)     # VA 0x6124E3E4 / 0x612AB7F4
PANORAMA_SID = 0x00F1


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def find_option_lists(buf):
    """12-byte entries {u32 value, u16 type, u16 strid, u32 ptr}, values 1,3,2,4,9,10."""
    want = [1, 3, 2, 4, 9, 10]
    out = []
    for o in range(0, len(buf) - 72, 4):
        if all(struct.unpack_from("<I", buf, o + 12 * k)[0] == want[k] for k in range(6)):
            val, typ, sid, ptr = struct.unpack_from("<IHHI", buf, o + 60)
            if typ == 4:            # label lists handled separately
                continue
            out.append((o, val, typ, sid, ptr))
    return out


def main():
    raw = open(BASE_FW, "rb").read()
    blocks = parse_blocks(raw)
    assert len(blocks) == 5 and blocks[0]["flags"] == 0x100
    body = bytearray(descramble(blocks[0]["body"]))
    ranges = load_ranges(bytes(body))
    patches = []

    def add(off, new, note, old=None):
        old = bytes(body[off:off + len(new)]) if old is None else old
        body[off:off + len(new)] = new
        patches.append({"offset": hex(off), "old": old.hex(), "new": bytes(new).hex(), "note": note})

    # 1) ratio table: id 6 7:6 -> 65:24
    assert bytes(body[RATIO_OFF:RATIO_OFF + 22]) == RATIO_OLD
    add(RATIO_OFF + 12, bytes([65, 24]), "aspect id6 ratio 7:6 -> 65:24", bytes([7, 6]))

    # 2) capture geometry tables
    for o in SIZE_TABLES:
        rows = [struct.unpack_from("<2H", body, o + 4 * k) for k in range(9)]
        w1, h1 = rows[0]
        w3, h3 = rows[2]
        w6, h6 = rows[5]
        assert h1 and h3 and h6, hex(o)
        assert abs(w6 / h6 - 7 / 6) < 0.01, hex(o)
        w = max(w1, w3)
        h = max(16, int(w * 24 / 65 / 16 + 0.5) * 16)
        add(o + 4 * 5, struct.pack("<2H", w, h),
            f"aspect id6 geometry {w6}x{h6} -> {w}x{h} @VA 0x{IB+o:08X}")

    # 3) menu labels: repurpose the never-offered 17:9 slot as Panorama
    for o in LABEL_LISTS:
        v, t, sid, cond = struct.unpack_from("<IHHI", body, o + 60)
        assert (v, t, sid) == (10, 4, 0xCBD), (hex(o), v, t, hex(sid))
        add(o + 60, struct.pack("<IHHI", 6, 4, PANORAMA_SID, cond),
            f"menu label 17:9 -> Panorama @VA 0x{IB+o:08X}")

    # 4) icon option lists: 17:9 -> aspect id 6
    opts = find_option_lists(bytes(body))
    assert len(opts) >= 20, len(opts)
    for o, val, typ, sid, ptr in opts:
        add(o + 60, struct.pack("<IHHI", 6, typ, sid, ptr),
            f"aspect option list 17:9 -> 6 @VA 0x{IB+o:08X}")

    # 5) real-camera section gate (XIP regions are allowed only when the byte
    #    already exists in the stock image; no new code/data is added there).
    regions = [(RATIO_OFF + 12, 2, "ratio id6")]
    regions += [(o + 20, 4, f"size table {o:#x}") for o in SIZE_TABLES]
    regions += [(o + 60, 12, f"label list {o:#x}") for o in LABEL_LISTS]
    regions += [(o + 60, 12, f"option list {o:#x}") for o, *_ in opts]
    loaded = []
    xip = []
    for off, ln, label in regions:
        try:
            loaded.append((check_loaded(ranges, off, ln, label), off, ln, label))
        except SystemExit:
            xip.append((off, ln, label))
    check_no_overlap(regions)
    print(f"section gate: {len(loaded)} writes inside loaded sections, {len(xip)} in-place XIP rewrites")
    for sec, off, ln, label in loaded[:8]:
        print(f"  {sec:<6} {off:#010x}+{ln}B  {label}")
    if xip:
        print(f"  XIP (existing bytes only): {len(xip)} sites, e.g. "
              + ", ".join(hex(o) for o, _, _ in xip[:5]))

    # 6) container rebuild (head/0x1C zeroed; tail keeps its checksum field)
    head, tail = bytearray(blocks[0]["head"]), bytearray(blocks[0]["tail"])
    h = bytearray(head)
    h[0x1C:0x20] = b"\0" * 4
    tb = bytearray(tail)
    tb[0x1C:0x20] = b"\0" * 4
    ck = (-(sum32(bytes(h)) + sum32(bytes(body)) + sum32(bytes(tb)))) & 0xFFFFFFFF
    tail[0x1C:0x20] = struct.pack("<I", ck)
    enc = scramble(bytes(body)) if blocks[0]["flags"] else bytes(body)
    out = bytearray()
    for i, blk in enumerate(blocks):
        out += (bytes(head) + enc + bytes(tail)) if i == 0 else \
               (blk["head"] + blk["body"] + blk["tail"])
    assert len(out) == len(raw)

    chk = parse_blocks(bytes(out))[0]
    ch = bytearray(chk["head"])
    ch[0x1C:0x20] = b"\0" * 4
    cbody = descramble(chk["body"]) if chk["flags"] else chk["body"]
    ok = (sum32(bytes(ch)) + sum32(cbody) + sum32(chk["tail"])) & 0xFFFFFFFF
    assert ok == 0, f"checksum failed {ok:#x}"
    assert cbody == bytes(body)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "wb").write(out)
    print(f"wrote {OUT}")
    print(f"  size {len(out):,}  sha256 {sha256(bytes(out))}")
    print(f"  patches {len(patches)}  changed bytes {sum(len(p['new'])//2 for p in patches)}")

    pj = {
        "format": "e125-fw-byte-patches/1",
        "profile": "E125 v1.0.17 XPAN 65:24 phase-1 geometry (on v1.0.15 Stage13)",
        "base": {"file": os.path.basename(BASE_FW), "sha256": sha256(raw)},
        "output": {"file": os.path.basename(OUT), "sha256": sha256(bytes(out)), "size": len(out)},
        "scope": "geometry + menu label only; AF/LV switch sites not ported",
        "patches": patches,
    }
    os.makedirs(os.path.dirname(PJ), exist_ok=True)
    json.dump(pj, open(PJ, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"  patch json {PJ}")


if __name__ == "__main__":
    main()
