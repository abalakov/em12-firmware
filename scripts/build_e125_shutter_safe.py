#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.26: electronic shutter sound on the *verified-stable* v1.0.15 base.

v1.0.24/25 stacked the shutter feature onto v1.0.23 (the XPAN experiment:
capture-crop / LV / AF still unverified on real hardware).  This build instead
uses v1.0.15 -- the Stage13 LOOK firmware that already passed real-camera
acceptance -- and stacks the same shutter menu + the user-supplied MP3 sample.

Risk profile:
  * Same section-table extension as v1.0.24 (3 words, sec2 start -> 0x235FE0).
    The 0xF000 gap it enables is pristine FF in both v1.0.15 and v1.0.23, and
    sec1's end (also the audio bank-1 end immediate) is untouched.
  * No XPAN geometry/LV/menu changes (those live only in v1.0.16+).
  * WAV embedded in the reserved gap bank, same as v1.0.25.

SOURCE AUDIO: D:/Downloads/clear-camera-shutter-sound.mp3
NOTE: ID3 title "Clear camera shutter sound" -- NOT a Sony A7M5 original.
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

BASE_FW = ROOT / "firmware/E125_v1.0.15_STAGE13_LOOK.BIN"
OUT = ROOT / "firmware/E125_v1.0.26_SHUTTER_SAFE.BIN"
PJ = ROOT / "patches/E125_v1.0.26_SHUTTER_SAFE.patch.json"
SHUTTER_JSON = Path("F:/User/OM-EM12_ARCHIVE_20261206/db_firmware/_extracted/assets/shutter/multibody/em1ii-3.7.json")
WAV = Path("F:/User/OM-EM12/em12-firmware/_verify/tmp/shutter/a7_shutter_clean.wav")
SRC_MP3 = Path("D:/Downloads/clear-camera-shutter-sound.mp3")

IB = 0x60021020
GAP_BODY = 0x23BBE0
GAP_VA = IB + GAP_BODY
RANGE_TBL = 0x2395C0
BANK_TBL = 0x239610


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def check(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")


def main():
    wav = WAV.read_bytes()
    check(wav[:4] == b"RIFF" and wav[8:12] == b"WAVE", "WAV header")
    check(struct.unpack_from("<H", wav, 22)[0] == 2, "WAV channels=2")
    check(struct.unpack_from("<I", wav, 24)[0] == 48000, "WAV rate=48000")
    check(struct.unpack_from("<H", wav, 34)[0] == 16, "WAV bits=16")
    wav_sz = len(wav)
    check(wav_sz <= 0x9400, f"WAV too big for gap cavity: {wav_sz}")

    raw = BASE_FW.read_bytes()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])

    src = json.loads(SHUTTER_JSON.read_text(encoding="utf-8"))
    check(src["source"]["sha256"].startswith("691a8a8e"), "unexpected upstream source")
    check(sha256(descramble(parse_blocks(
        (ROOT / "firmware/E125_v3.7.0_FACTORY.BIN").read_bytes())[0]["body"])) ==
          src["source"]["decoded_block0_sha256"], "factory body mismatch")

    # --- section-table extension (identical to v1.0.24) ---
    tbl = SEC_TABLE - IMAGE_BASE + 12
    old_sec2 = struct.pack("<III", *struct.unpack_from("<III", body, tbl))
    check(old_sec2 == struct.pack("<III", 0x602AE000, 0x407ED000, 0x602AE000),
          f"unexpected sec2 table: {old_sec2.hex()}")
    new_sec2 = struct.pack("<III", IMAGE_BASE + 0x235FE0, 0x40560020 + 0x235FE0,
                           IMAGE_BASE + 0x235FE0)
    body[tbl:tbl + 12] = new_sec2
    ranges = load_ranges(bytes(body))

    edits = [(tbl, new_sec2, old_sec2, "sec2 start extended to body 0x235FE0")]

    # --- 50 upstream shutter patches ---
    for x in src["patches"]:
        off = x["offset"]
        old = base64.b64decode(x["old"])
        new = base64.b64decode(x["new"])
        cur = bytes(body[off:off + len(old)])
        check(cur == old, f"{x['label']} @{off:#x}: {cur.hex()} != {old.hex()}")
        edits.append((off, new, old, x["label"]))

    # Overlap / loaded checks for the independent (upstream) patches only.
    # The WAV pointer edits are applied *after* runtime_state, inside it.
    base_spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in base_spans:
        if label.startswith("sec2 start"):
            continue
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(base_spans)
    for off, new, old, label in edits:
        body[off:off + len(new)] = new

    # --- WAV payload into the reserved gap bank ---
    check(all(x == 0xFF for x in body[GAP_BODY:GAP_BODY + wav_sz]),
          "gap bank cavity not pristine FF")
    edits.append((GAP_BODY, wav, bytes([0xFF]) * wav_sz, "shutter WAV payload"))
    body[GAP_BODY:GAP_BODY + wav_sz] = wav

    # PCM range descriptors -> WAV PCM span (inside runtime_state, post-write)
    pcm_start = GAP_VA + 44
    pcm_end = GAP_VA + wav_sz
    ok_load = bool(check_loaded(ranges, GAP_BODY, wav_sz, "WAV gap bank"))
    check(ok_load, "WAV gap bank not loaded")
    for i in range(4):
        o = RANGE_TBL + 4 + i * 8
        old = bytes(body[o:o + 8])
        new = struct.pack("<II", pcm_start, pcm_end)
        edits.append((o, new, old, f"PCM range[{i}] -> WAV"))
        body[o:o + 8] = new

    # bank descriptors -> WAV (inside runtime_state, post-write)
    for i in range(6):
        o = BANK_TBL + i * 8
        old = bytes(body[o:o + 8])
        new = struct.pack("<II", GAP_VA, wav_sz)
        edits.append((o, new, old, f"bank[{i}] -> WAV"))
        body[o:o + 8] = new

    # OE checksum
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
        "version": "v1.0.26",
        "feature": "electronic shutter sound + user WAV on stable v1.0.15 base",
        "base": {"file": BASE_FW.name, "sha256": sha256(raw),
                 "note": "Stage13 LOOK firmware, real-camera accepted"},
        "upstream": {"file": str(SHUTTER_JSON), "profile": "em1ii-3.7",
                     "sha256": sha256(SHUTTER_JSON.read_bytes()),
                     "classification": "DEVICE_TEST_CANDIDATE"},
        "source_audio": {
            "file": str(SRC_MP3),
            "sha256": sha256(SRC_MP3.read_bytes()) if SRC_MP3.exists() else None,
            "id3_title": "Clear camera shutter sound",
            "note": "NOT a Sony A7M5 original shutter sound; generic sample",
            "converted": {"file": WAV.name, "sha256": sha256(wav),
                          "rate": 48000, "channels": 2, "bits": 16,
                          "duration_s": round((wav_sz - 44) / (48000 * 4), 4),
                          "bytes": wav_sz},
        },
        "risk": {
            "section_table": "3 words, sec2 start -> 0x235FE0 (same as v1.0.24); "
                             "0xF00 gap is pristine FF, sec1 end untouched",
            "not_included": "no XPAN geometry/LV/menu changes (v1.0.16+)",
            "audio_hardware": "emulator cannot verify actual sound output",
        },
        "gap_bank": {"body": hex(GAP_BODY), "va": hex(GAP_VA), "size": wav_sz,
                     "pcm_start": hex(pcm_start), "pcm_end": hex(pcm_end)},
        "output": {"file": OUT.name, "sha256": sha256(bytes(out)), "size": len(out)},
        "patches": [
            {"decoded_body_offset": hex(o), "before": old.hex(), "after": n.hex(),
             "label": lbl}
            for o, n, old, lbl in edits
        ],
    }
    PJ.write_text(json.dumps(pj, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"base   : {BASE_FW.name}")
    print(f"WAV    : {wav_sz} B, {(wav_sz-44)/(48000*4):.4f}s @48k/16b/2ch")
    print(f"patches: {len(edits)} ({sum(len(n) for _, n, _, _ in edits)} bytes)")
    print(f"sha256 : {sha256(bytes(out))}")
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


if __name__ == "__main__":
    main()
