# -*- coding: utf-8 -*-
"""Build the E125 (OM-D E-M1 II v3.7.0) firmware v1.1.01.

v1.1.01 = v1.0.06 base (auto ISO 25600) + Stage13 six film LOOKs, nothing else.

Why this composition
--------------------
v1.0.06 (NO_IR_NO_UI, SHA cbc8b3e5…) is the last known-good build that the
camera ran cleanly (it is the build that recovered the camera from the
v1.0.12 address-overrun brick).  v1.1.01 deliberately rebuilds from that
baseline instead of from the v1.0.17+ line (XPAN / LUT8 / shutter / focus),
which the user has parked.

Kept from v1.0.06:
  auto-iso-25600   9 patches   自动 ISO 上限 25600（真机已验证）

Dropped from v1.0.06 (user request):
  ring-native      13 patches  光圈环 / 光圈调节
  focus-stack-all-lens  1      全镜头焦点堆栈（焦点包围）

Added - Stage13 film LOOK core (E-M1X mod, ported to E125 in v1.0.15):
  code cave blob    1 x 0x240 B at 0x12C58A4 (6 LOOKs + applier wrapper)
  call site         1 at 0x3CB893 (call applier -> jmp wrapper)
  profile count     1 at 0x4BC710 (0x06 -> 0x0B)
  descriptor tables 4 tables x 6 entries x 12 B = 24

Dropped from the Stage13 bundle - unrelated to LOOK (docs/…Stage13报告 §7.4):
  video-limit       3 patches  视频限时解除
  fcs-whitelist    1 patch    景深合成白名单 = 焦点堆栈（与“不要焦点包围”冲突）

So v1.1.01 contains strictly: auto ISO 25600 + six film LOOKs.

The internal version field stays 0x3700 (the updater rejects anything else),
the container checksum is recomputed, and every write target is gated through
the real-camera section loader model before a single byte is written.

Usage:
    python scripts/build_e125_v1101.py [--with-video-limit]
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
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

IB = 0x60021020
E125 = str(ROOT / "firmware" / "E125_v3.7.0_FACTORY.BIN")
ISO_JSON = str(ROOT / "upstream" / "E125_auto_iso_25600.patch.json")
S13 = str(ROOT / "upstream" / "stage13_v2400.json")
OUT = str(ROOT / "firmware" / "E125_v1.1.01_LOOK_ONLY.BIN")
PJ_OUT = str(ROOT / "patches" / "E125_v1.1.01_LOOK_ONLY.patch.json")

# ---- E-M1X reference (blob source only) --------------------------------
CAVE_EM1X = 0xB49E0

# ---- E125 anchors (verified byte-identical against E-M1X) -------------
E125_CALL = 0x3CB893
E125_APPL = 0x3CB622
E125_PROP = 0x2B95E2
E125_RET = 0x3CB898
E125_CAVE = 0x12C58A4          # 0xFF run, 104 KB, inside sec6
E125_VIDEO = (0x3339B2, 0x3339B6)
E125_FCS = 0x635A2A
E125_TABLES = (0x126B4F8, 0x126E518, 0x1278FB0, 0x127C048)
E125_CNT = 0x4BC710            # profile count byte 0x06 -> 0x0B
NAME_DELTAS = (0x00, 0x06, 0x11, 0x1D, 0x24, 0x2D)


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def load_blob():
    """Rebuild the Stage13 cave blob (0x240 B) from the official manifest.

    The manifest is expressed against the E-M1X cave base 0xB49E0; every byte
    it does not mention stays 0xFF.
    """
    d = json.load(open(S13, encoding="utf-8"))
    buf = bytearray(b"\xff" * 0x240)
    for p in d["patches"]:
        off = int(p["offset"], 16) - CAVE_EM1X
        data = bytes.fromhex(p["data"])
        for i, b in enumerate(data):
            if 0 <= off + i < len(buf):
                buf[off + i] = b
    return bytes(buf)


def load_iso_patches():
    doc = json.load(open(ISO_JSON, encoding="utf-8"))
    pl = doc["patches"] if isinstance(doc, dict) else doc
    return [(p.get("label", "iso"), int(p["decoded_body_offset"], 16),
             bytes.fromhex(p["before"]), bytes.fromhex(p["after"]))
            for p in pl]


def main():
    with_video_limit = "--with-video-limit" in sys.argv

    raw = open(E125, "rb").read()
    blocks = parse_blocks(raw)
    print(f"stock E125 {len(raw):,} bytes, {len(blocks)} blocks")
    b0 = blocks[0]
    plain = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])

    # ------------------------------------------------------------------
    print()
    print("=" * 78)
    print("0. real-camera section gate (E125 is a flash-copy family)")
    print("=" * 78)
    ranges = load_ranges(plain)
    for nm, lo, hi in ranges:
        print(f"  {nm:<6} [{lo:#010x}, {hi:#010x})  {(hi - lo) / 1024:8.1f} KB")

    write_regions = []   # (off, len, label)

    # ------------------------------------------------------------------
    print()
    print("=" * 78)
    print("1. v1.0.06 carry-over: auto ISO 25600")
    print("=" * 78)
    patches = []        # (off, old, new, note)

    def add(off, old, new, note):
        assert plain[off:off + len(old)] == old, \
            f"0x{off:X}: expected {old.hex()} got {plain[off:off+len(old)].hex()}"
        patches.append((off, bytes(old), bytes(new), note))
        plain[off:off + len(new)] = new

    iso = load_iso_patches()
    for label, off, old, new in iso:
        add(off, old, new, f"auto-iso-25600: {label}")
        write_regions.append((off, len(new), f"auto-iso {label}"))
    print(f"  auto ISO 25600: {len(iso)} patches applied")
    for off, old, new, note in patches:
        print(f"    0x{off:08X} {old.hex()} -> {new.hex()}   {note}")

    # ------------------------------------------------------------------
    print()
    print("=" * 78)
    print("2. Stage13 film LOOK core")
    print("=" * 78)

    # 2a. relocate the cave blob
    blob = bytearray(load_blob())
    cave_va = IB + E125_CAVE

    def patch_rel32(off, target_va):
        struct.pack_into("<i", blob, off + 1, target_va - (cave_va + off))

    def patch_imm32(off, value):
        struct.pack_into("<I", blob, off + 2, value)

    patch_rel32(0x2B, IB + E125_APPL)       # call the original applier
    patch_rel32(0x66, IB + E125_PROP)       # call the property reader (0xD3)
    patch_rel32(0x5B, IB + E125_RET)        # jmp back to the original caller
    patch_imm32(0x75, cave_va + 0x8C)       # mode->record LUT
    patch_imm32(0x81, cave_va + 0x94)       # record table

    for off, label in ((0x2B, "call applier"), (0x66, "call prop reader"),
                       (0x5B, "jmp return")):
        tgt = (cave_va + off + struct.unpack_from("<i", blob, off + 1)[0]) & 0xFFFFFFFF
        print(f"  blob+0x{off:02X} ({label:<16}) -> VA 0x{tgt:08X}")
    print(f"  blob+0x75 LUT imm32 -> 0x{struct.unpack_from('<I', blob, 0x77)[0]:08X} "
          f"(cave+0x8C = 0x{cave_va + 0x8C:08X})")
    print(f"  blob+0x81 TBL imm32 -> 0x{struct.unpack_from('<I', blob, 0x83)[0]:08X} "
          f"(cave+0x94 = 0x{cave_va + 0x94:08X})")
    names = blob[0x200:0x239]
    print(f"  LOOK names: {[x.decode('ascii') for x in names.split(b'\\x00') if x]}")

    old_cave = bytes(plain[E125_CAVE:E125_CAVE + 0x240])
    assert old_cave == b"\xff" * 0x240, "cave is not empty in stock firmware"
    plain[E125_CAVE:E125_CAVE + 0x240] = bytes(blob)
    patches.append((E125_CAVE, old_cave, bytes(blob),
                    "Stage13 wrapper blob (relocated for E125)"))
    write_regions.append((E125_CAVE, 0x240, "Stage13 blob"))

    # 2b. call site -> jmp cave
    new_call = b"\xdc" + struct.pack("<i", cave_va - (IB + E125_CALL))
    add(E125_CALL, bytes.fromhex("cd8ffdf060"), new_call,
        "call applier -> jmp Stage13 wrapper")
    write_regions.append((E125_CALL, 5, "call site"))

    # 2c. profile count byte
    assert plain[E125_CNT] == 0x06, f"count byte is 0x{plain[E125_CNT]:02X}, expected 06"
    add(E125_CNT, bytes([0x06]), bytes([0x0B]),
        "picture-profile count byte 0x06 -> 0x0B (6 LOOKs visible)")
    write_regions.append((E125_CNT, 1, "count byte"))

    # 2d. four LOOK descriptor tables
    for t in E125_TABLES:
        for k in range(6):
            eoff = t + k * 12
            kind, idv = struct.unpack_from("<HH", plain, eoff)
            assert kind == 4, f"table 0x{t:X} entry {k}: kind={kind}"
            new_entry = (struct.pack("<HH", 1, 0x001B)
                         + struct.pack("<I", cave_va + 0x200 + NAME_DELTAS[k])
                         + plain[eoff + 8:eoff + 12])
            patches.append((eoff, bytes(plain[eoff:eoff + 12]), bytes(new_entry),
                            f"LOOK descriptor table 0x{t:08X} entry {k}"))
            plain[eoff:eoff + 12] = new_entry
        write_regions.append((t, 72, f"descr table 0x{t:x}"))

    # ------------------------------------------------------------------
    print()
    print("=" * 78)
    print("3. optional extras")
    print("=" * 78)
    if with_video_limit:
        add(E125_VIDEO[0], bytes.fromhex("c809"), bytes.fromhex("c804"),
            "video: branch re-routed to the huge-limit path")
        add(E125_VIDEO[1], bytes.fromhex("2ccc06ca052c201c"),
            bytes.fromhex("fccc70707070cbcb"),
            "video: mov 1740/7200 -> mov 0x70707070 + nop nop")
        write_regions.append((E125_VIDEO[0], 2, "video beq"))
        write_regions.append((E125_VIDEO[1], 10, "video mov"))
        print("  video time-limit unlock: INCLUDED (--with-video-limit)")
    else:
        print("  video time-limit unlock: excluded (LOOK-only build)")
    print("  Stage13 景深合成白名单 (0x635A2A): always excluded "
          "(焦点堆栈，与“不要焦点包围”冲突)")

    # ------------------------------------------------------------------
    print()
    print("=" * 78)
    print("4. section gate + overlap gate")
    print("=" * 78)
    for off, ln, label in write_regions:
        sec = check_loaded(ranges, off, ln, label)
        print(f"  OK  {label:<28} {off:#010x}+{ln}B  -> {sec}")
    check_no_overlap(write_regions)
    print("  OK  no write-region overlap")

    # ------------------------------------------------------------------
    print()
    print("=" * 78)
    print("5. write the firmware")
    print("=" * 78)
    head = bytearray(b0["head"])
    tail = bytearray(b0["tail"])
    h = bytearray(head)
    h[0x1C:0x20] = b"\x00" * 4
    tb = bytearray(tail)
    tb[0x1C:0x20] = b"\x00" * 4
    x = sum32(bytes(tb))
    ck = (-(sum32(bytes(h)) + sum32(bytes(plain)) + x)) & 0xFFFFFFFF
    tail[0x1C:0x20] = struct.pack("<I", ck)
    enc = scramble(bytes(plain)) if b0["flags"] else bytes(plain)

    out = bytearray()
    for i, blk in enumerate(blocks):
        if i == 0:
            out += bytes(head) + enc + bytes(tail)
        else:
            out += blk["head"] + blk["body"] + blk["tail"]
    assert len(out) == len(raw)

    # self check: re-parse and verify the container
    chk = parse_blocks(bytes(out))[0]
    chk_head = bytearray(chk["head"])
    chk_head[0x1C:0x20] = b"\x00" * 4
    chk_body = descramble(chk["body"]) if chk["flags"] else chk["body"]
    ok = (sum32(bytes(chk_head)) + sum32(chk_body) + sum32(chk["tail"])) & 0xFFFFFFFF
    print(f"  block0 checksum verify: sum = 0x{ok:08X} {'OK' if ok == 0 else 'FAIL'}")
    assert ok == 0, "block0 checksum failed"
    assert chk["head"][0x10:0x12] == b0["head"][0x10:0x12], "internal version changed"
    print(f"  internal version kept at {b0['head'][0x10:0x12].hex()} (0x3700)")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "wb").write(out)
    changed = sum(len(o) for _, o, _, _ in patches)
    print(f"  wrote {OUT}")
    print(f"  size {len(out):,}  sha256 {sha256(bytes(out))}")
    print(f"  patches: {len(patches)}  bytes changed: {changed}")

    # ------------------------------------------------------------------
    pj = {
        "format": "e125-fw-byte-patches/1",
        "profile": "E125 v1.1.01 = v1.0.06 base (auto ISO 25600) + Stage13 six film LOOKs",
        "base": {"file": os.path.basename(E125), "sha256": sha256(raw)},
        "output": {"file": os.path.basename(OUT), "sha256": sha256(bytes(out)),
                   "size": len(out)},
        "block": 0,
        "changed_bytes": changed,
        "features": {
            "kept_from_v1.0.06": ["auto-iso-25600 (9)"],
            "added": ["stage13 film LOOK core (27)"],
            "dropped": ["ring-native / 光圈调节 (13)",
                        "focus-stack-all-lens / 焦点包围 (1)",
                        "stage13 video-limit (3)",
                        "stage13 fcs-whitelist / 景深合成白名单 (1)"],
        },
        "patches": [{"offset": f"0x{off:08X}", "data": n.hex(), "note": note}
                    for off, o, n, note in patches],
    }
    os.makedirs(os.path.dirname(PJ_OUT), exist_ok=True)
    json.dump(pj, open(PJ_OUT, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"  patch json: {PJ_OUT}")


if __name__ == "__main__":
    main()
