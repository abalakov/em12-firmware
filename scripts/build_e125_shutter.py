#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.24: add the electronic-shutter-sound menu/volume feature to v1.0.23.

The 50 byte patches come from db-firmware v0.4.7's DEVICE_TEST_CANDIDATE profile
`shutter/multibody/em1ii-3.7.json`, which was generated against the *factory*
E125 image (sha256 691a8a8e...).  All of its patch `old` bytes still match
v1.0.23, so the feature can be stacked on top of the XPAN work.

The feature uses the stock sound resources already present in E125 firmware;
it adds a "Electronic Shutter Sound" / "Shutter Volume" menu with levels
1..5 and Off.  It does NOT embed a third-party PCM sample.
"""
import base64
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402
from apply_lut_v4 import SEC_TABLE, IMAGE_BASE  # noqa: E402

BASE_FW = ROOT / "firmware/E125_v1.0.23_XPAN_CAPTURE2.BIN"
OUT = ROOT / "firmware/E125_v1.0.24_ELECTRONIC_SHUTTER.BIN"
PJ = ROOT / "patches/E125_v1.0.24_ELECTRONIC_SHUTTER.patch.json"
SHUTTER_JSON = Path("F:/User/OM-EM12_ARCHIVE_20261206/db_firmware/_extracted/assets/shutter/multibody/em1ii-3.7.json")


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
    src = json.loads(SHUTTER_JSON.read_text(encoding="utf-8"))
    check(src["source"]["sha256"].startswith("691a8a8e"), "unexpected upstream source")
    check(sha256(descramble(parse_blocks(
        (ROOT / "firmware/E125_v3.7.0_FACTORY.BIN").read_bytes())[0]["body"])) ==
          src["source"]["decoded_block0_sha256"], "factory body mismatch")

    # Upstream's 19 runtime code/data patches live at body 0x236570..0x23BBD8,
    # which on a real camera is the unloaded gap between sec1 and sec2.  Extend
    # sec2 *backwards* to body 0x235FE0 by rewriting its 3 table words only;
    # sec1's end (also the audio bank-1 end immediate) stays untouched.
    k = 0x1FAC1000  # dest - flash, constant across all 9 sections
    sec2_start_dest = IMAGE_BASE + 0x235FE0
    sec2_start_flash = 0x40560020 + 0x235FE0
    tbl = SEC_TABLE - IMAGE_BASE + 12
    old_sec2 = struct.pack("<III", *struct.unpack_from("<III", body, tbl))
    check(old_sec2 == struct.pack("<III", 0x602AE000, 0x407ED000, 0x602AE000),
          f"unexpected sec2 table: {old_sec2.hex()}")
    new_sec2 = struct.pack("<III", sec2_start_dest, sec2_start_flash, sec2_start_dest)
    body[tbl:tbl + 12] = new_sec2
    # Re-derive ranges from the modified table; the gate now sees the gap as loaded.
    ranges = load_ranges(bytes(body))

    edits = []
    edits.append((tbl, new_sec2, old_sec2, "sec2 start extended to body 0x235FE0"))
    for x in src["patches"]:
        off = x["offset"]
        old = base64.b64decode(x["old"])
        new = base64.b64decode(x["new"])
        cur = bytes(body[off:off + len(old)])
        check(cur == old, f"{x['label']} @{off:#x}: {cur.hex()} != {old.hex()}")
        edits.append((off, new, old, x["label"]))

    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        if label.startswith("sec2 start"):
            continue  # loader table itself lives outside the copied sections
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)

    for off, new, old, label in edits:
        body[off:off + len(new)] = new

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
    check((sum32(bytes(ch)) + sum32(cb) + sum32(chk["tail"])) & 0xFFFFFFFF == 0,
          "block0 checksum failed")

    OUT.write_bytes(out)
    pj = {
        "format": "e125-fw-byte-patches/1",
        "version": "v1.0.24",
        "feature": "electronic shutter sound menu + volume (db-firmware em1ii-3.7 candidate)",
        "base": {"file": BASE_FW.name, "sha256": sha256(raw)},
        "upstream": {"file": str(SHUTTER_JSON), "profile": "em1ii-3.7",
                     "sha256": sha256(SHUTTER_JSON.read_bytes()),
                     "classification": "DEVICE_TEST_CANDIDATE"},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "patches": [
            {"decoded_body_offset": hex(o), "before": old.hex(), "after": n.hex(), "label": lbl}
            for o, n, old, lbl in edits
        ],
    }
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"base   : {BASE_FW.name}")
    print(f"patches: {len(edits)} ({sum(len(n) for _, n, _, _ in edits)} bytes)")
    print(f"sha256 : {sha256(bytes(out))}")
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


if __name__ == "__main__":
    main()
