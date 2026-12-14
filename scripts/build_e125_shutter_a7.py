#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build v1.0.25: embed a user-supplied WAV as the electronic shutter sound.

Based on v1.0.24 (electronic shutter menu + volume).  The db-firmware E125
profile reserves a "gap bank" at runtime VA 0x6025cc00 (body 0x23bbe0), which
v1.0.24's sec2 extension made loaded.  We write the WAV there and repoint all
bank descriptors + PCM range descriptors at it so every shutter slot plays it.

SOURCE AUDIO: D:/Downloads/clear-camera-shutter-sound.mp3
NOTE: that file's ID3 title is "Clear camera shutter sound" (2024, generic
freesound-style sample).  It is NOT a Sony A7M5 original shutter recording.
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

BASE_FW = ROOT / "firmware/E125_v1.0.24_ELECTRONIC_SHUTTER.BIN"
OUT = ROOT / "firmware/E125_v1.0.25_SHUTTER_A7.BIN"
PJ = ROOT / "patches/E125_v1.0.25_SHUTTER_A7.patch.json"
WAV = Path("F:/User/OM-EM12/em12-firmware/_verify/tmp/shutter/a7_shutter_clean.wav")
SRC_MP3 = Path("D:/Downloads/clear-camera-shutter-sound.mp3")

IB = 0x60021020
GAP_BODY = 0x23BBE0          # reserved gap bank in v1.0.24's loaded sec2
GAP_VA = IB + GAP_BODY       # 0x6025cc00
RANGE_TBL = 0x2395C0         # count(4) + 4 x (start,end)
BANK_TBL = 0x239610          # 6 x (addr,size)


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
    ranges = load_ranges(bytes(body))
    check(bool(check_loaded(ranges, GAP_BODY, wav_sz, "gap bank WAV")),
          "gap bank not loaded")

    # gap cavity must be pristine FF
    check(all(x == 0xFF for x in body[GAP_BODY:GAP_BODY + wav_sz]),
          "gap cavity not pristine FF")

    edits = []

    # 1) WAV payload into gap bank
    edits.append((GAP_BODY, wav, bytes([0xFF]) * wav_sz, "A7 shutter WAV payload"))

    # 2) PCM range descriptors -> new WAV PCM span (skip 44-byte WAV header)
    pcm_start = GAP_VA + 44
    pcm_end = GAP_VA + wav_sz
    old_ranges = []
    for i in range(4):
        o = RANGE_TBL + 4 + i * 8
        old = bytes(body[o:o + 8])
        old_ranges.append(old)
        new = struct.pack("<II", pcm_start, pcm_end)
        edits.append((o, new, old, f"PCM range[{i}] -> A7 WAV"))

    # 3) bank descriptors -> new WAV (addr,size), all 6 slots
    for i in range(6):
        o = BANK_TBL + i * 8
        old = bytes(body[o:o + 8])
        new = struct.pack("<II", GAP_VA, wav_sz)
        edits.append((o, new, old, f"bank[{i}] -> A7 WAV"))

    spans = [(o, len(n), lbl) for o, n, _, lbl in edits]
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} not loaded")
    check_no_overlap(spans)

    for off, new, old, label in edits:
        body[off:off + len(new)] = new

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
        "version": "v1.0.25",
        "feature": "embed user WAV as electronic shutter sound (experimental)",
        "base": {"file": BASE_FW.name, "sha256": sha256(raw)},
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
    print(f"gap    : body {GAP_BODY:#x} VA {GAP_VA:#x}")
    print(f"patches: {len(edits)} ({sum(len(n) for _, n, _, _ in edits)} bytes)")
    print(f"sha256 : {sha256(bytes(out))}")
    print(f"out    : {OUT}")
    print(f"patch  : {PJ}")


if __name__ == "__main__":
    main()
