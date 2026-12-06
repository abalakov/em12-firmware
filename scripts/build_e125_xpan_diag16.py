#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.23-DIAG16: positive-control locator for the CAPTURE HEIGHT source.

Background
----------
The previous DIAG_H failed because its offsets were wrong (they sat outside
the real table rows).  This version uses a POSITIVE CONTROL instead:

The 16:9 aspect is known to WORK on real hardware -- a 16:9 shot really comes
out 5184x2920, i.e. the height 2920 is genuinely read from a table.  So we
change ONLY the 16:9 height fields (2920) to four DISTINCT marker values.
Flash it, shoot ONE 16:9 photo, read its pixel height:

    2496 -> stride8  table 16:9 height  @0xB17442 (u16)
    2512 -> u32      table 16:9 height  @0xB96258 (u32)
    2528 -> jpeg_out table 16:9 height  @0xFF163A (u16)
    2544 -> u16whcode table 16:9 height @0x4E9CDC (u16)
    2920 -> none of these (height read elsewhere / code-derived)
    3888 -> height field rejected, fell back to full sensor height

Each offset was verified to sit inside a valid table row (exact neighbourhood
dumped) and to be inside a loaded section.  Widths are NOT touched.
Built on v1.0.23.  THROWAWAY: restore v1.0.23 / final v1.0.24 afterwards.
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

BASE_FW = ROOT / "firmware/E125_v1.0.23_XPAN_CAPTURE2.BIN"
OUT = ROOT / "firmware/E125_v1.0.23_DIAG16.BIN"
PJ = ROOT / "patches/E125_v1.0.23_DIAG16.patch.json"

# (offset, byte-width, old-value, marker, label)
ITEMS = [
    (0xB17442, 2, 2920, 2496, "stride8 16:9 height"),
    (0xB96258, 4, 2920, 2512, "u32 16:9 height"),
    (0xFF163A, 2, 2920, 2528, "jpeg_out 16:9 height"),
    (0x4E9CDC, 2, 2920, 2544, "u16whcode 16:9 height"),
]

FMT = {2: "<H", 4: "<I"}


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
    for off, width, oldv, marker, label in ITEMS:
        old = bytes(body[off:off + width])
        check(old == struct.pack(FMT[width], oldv),
              f"{label} @{off:#x}: {old.hex()} != {oldv}")
        new = struct.pack(FMT[width], marker)
        edits.append((off, new, old, label))

    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)
    for off, new, _, _ in edits:
        body[off:off + len(new)] = new

    # read-back verification
    for off, width, _, marker, label in ITEMS:
        got = struct.unpack_from(FMT[width], body, off)[0]
        check(got == marker, f"{label} readback {got} != {marker}")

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
        "version": "v1.0.23-DIAG16",
        "feature": "throwaway positive-control locator for capture height source",
        "base": {"file": BASE_FW.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "read_me": "Flash, shoot ONE 16:9 JPG (height normally 2920), read height: "
                   "2496=stride8 / 2512=u32 / 2528=jpeg_out / 2544=u16whcode / "
                   "2920=none of these / 3888=rejected-fallback",
        "patches": [
            {"decoded_body_offset": hex(o), "before": old.hex(), "after": n.hex(), "label": lbl}
            for o, n, old, lbl in edits
        ],
    }
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"base   : {BASE_FW.name}")
    print(f"edits  : {len(edits)}")
    for o, n, old, lbl in edits:
        print(f"  {lbl:28s} @{o:#x} {old.hex()} -> {n.hex()} ({len(n)}B)")
    print(f"sha256 : {sha256(bytes(out))}")
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


if __name__ == "__main__":
    main()
