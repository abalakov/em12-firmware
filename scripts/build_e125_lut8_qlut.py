#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.33: add a Q-LUT entry to E125's native Button Function list.

UI-only stage.  Based on v1.0.32 (which already carries the H1 Custom LUT row).

E125's Camera Button Function detail screen is driven by three parallel
12-byte descriptor tables in block0:

    label  @ 0x128C084 + i*12   kind=4 sid=<UTF16 string> code=<function id>
    icon   @ 0x128C2A0 + i*12   kind=3 sid=<icon id>      code=<function id>
    help   @ 0x128C3E4 + i*12   kind=4 sid=<UTF16 string> code=<function id>

We repurpose function code 0x05A0 ("Flicker Scan", index 40) - a rarely used
video-only function - into Q-LUT by switching its label/help rows to kind=1
(direct pointer, the encoding already proven by v1.0.32) pointing at fresh
ASCII strings in the sec6 cave.  The icon row is left intact so the screen
still shows a badge, matching the reference layout.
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
BASE = ROOT / "firmware/E125_v1.0.32_LUT8_H1.BIN"
OUT = ROOT / "firmware/E125_v1.0.33_LUT8_QLUT.BIN"
PJ = ROOT / "patches/E125_v1.0.33_LUT8_QLUT.patch.json"

# sec6 cave (free region confirmed on v1.0.15/v1.0.32)
STR_BADGE = 0x12C5E00          # "Q-LUT"
STR_LABEL = 0x12C5E20          # "Custom LUT"
STR_HELP = 0x12C5E40           # two-line help text
BADGE_VA = IB + STR_BADGE
LABEL_VA = IB + STR_LABEL
HELP_VA = IB + STR_HELP

FUNC_CODE = 0x05A0             # Flicker Scan (repurposed)
LABEL_ROW = 0x128C264          # kind=4 sid=0xCF9 code=0x05A0
ICON_ROW = 0x128C390           # kind=3 sid=0x1C33 code=0x05A0
HELP_ROW = 0x128C5C4           # kind=4 sid=0xCEC code=0x05A0

BADGE = b"Q-LUT\x00"
LABEL = b"Custom LUT\x00"
HELP = b"Press: Custom LUT on/off.\x00"
HELP_PAD = b"\x00" * (0x60 - len(HELP))


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def check(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def main():
    raw = BASE.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])
    ranges = load_ranges(bytes(body))
    edits = []

    def add(off, new, label, old=None):
        new = bytes(new)
        old = bytes(body[off:off + len(new)]) if old is None else bytes(old)
        edits.append((off, new, old, label))

    # sanity: verify base already has the H1 Custom LUT row
    kind, sid, ptr, val = struct.unpack_from("<HHII", body, 0x122CF00 + 11 * 12)
    check((kind, sid) == (1, 0x1B), "base is not v1.0.32 H1 build")
    check(body[0x12C5DA4:0x12C5DAF] == b"Custom LUT\x00", "H1 label missing")

    # sanity: verify the three stock rows are the ones we expect
    for off, want_code, want_kind in [
        (LABEL_ROW, FUNC_CODE, 4), (ICON_ROW, FUNC_CODE, 3), (HELP_ROW, FUNC_CODE, 4)
    ]:
        k, s, p, v = struct.unpack_from("<HHII", body, off)
        check((k, v) == (want_kind, FUNC_CODE),
              f"unexpected row at {off:#x}: kind={k:#x} code={v:#x}")

    # sanity: string caves are free
    for off, data in [(STR_BADGE, BADGE), (STR_LABEL, LABEL), (STR_HELP, HELP)]:
        check(set(body[off:off + len(data)]) == {0xFF}, f"string cave {off:#x} not free")

    # write strings
    add(STR_BADGE, BADGE, "Q-LUT badge string")
    add(STR_LABEL, LABEL, "Q-LUT label string")
    add(STR_HELP, HELP + HELP_PAD, "Q-LUT help string")

    # kind=1 direct pointer, code preserved
    add(LABEL_ROW, struct.pack("<HHII", 1, 0x1B, LABEL_VA, FUNC_CODE),
        "Button Function: Flicker Scan -> Custom LUT")
    add(HELP_ROW, struct.pack("<HHII", 1, 0x1B, HELP_VA, FUNC_CODE),
        "Button Function help -> Q-LUT text")

    # badge: switch icon row kind 3 -> kind 1 with direct pointer to "Q-LUT"
    add(ICON_ROW, struct.pack("<HHII", 1, 0x1B, BADGE_VA, FUNC_CODE),
        "Button Function badge -> Q-LUT")

    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)
    for off, new, _, _ in edits:
        body[off:off + len(new)] = new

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
    PJ.write_text(json.dumps({
        "format": "e125-fw-byte-patches/1", "version": "v1.0.33",
        "feature": "UI-only: Q-LUT entry in native Button Function list",
        "base": {"file": BASE.name, "sha256": sha256(raw)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "patches": [{"decoded_body_offset": hex(o), "before": old.hex(),
                     "after": n.hex(), "label": lbl} for o, n, old, lbl in edits],
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print("edits", len(edits), "sha256", sha256(bytes(out)))


if __name__ == "__main__":
    main()
