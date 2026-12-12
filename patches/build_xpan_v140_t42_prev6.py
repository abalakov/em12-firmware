#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E125 XPAN — T42：T33 全量 + 改**输出尺寸表 asp6 的「档6」**（= 内嵌预览图尺寸）896x768 -> 1024x384。
关键发现：预览尺寸 = 输出表档 6（五画幅 100% 命中：4:3=1024x768/3:2=1008x672/16:9=1024x576/1:1=768x768/7:6=896x768）。
T26 只改了档 0（主图），档 6 从未动过 —— 这解释 T33-T40 全部零反应。

背景（报告 90）：
  T28/T29/T30 改的 `0x60B385xx`（带 id 字段、5 套基准）与 T31 改的 1:1 行、
  T32 改的 16:9 行，真机全部无反应 ⇒ 那批表不是取景/回放几何来源。
  真正来源是 `0x6021B1B0` 起的 9 画幅 {W,H} 平铺表（每项 4B，无 id 字段），
  每套 12 项 + (0,0) 哨兵，已找到三套基准：

    720×480   @ 0x6021B1B0  第6项(7:6) = 560×480  = 1.1667
    1008×672  @ 0x6021B1E4  第6项(7:6) = 784×672  = 1.1667
    1024×768  @ 0x6021B218  第6项(7:6) = 896×768  = 1.1667

  真机屏摄实测：16:9 回放比例 1.534（表内 720×404 = 1.782，肉眼不可辨）；
  65:24 回放比例 1.173 —— 与 7:6 的 1.167 几乎完全一致 ⇒ **这就是回放框的来源**。
  16:9 项 720×404 = 1.782 而照片 1.7756，差异 0.4% 故 16:9 「没变形」；
  7:6 项 1.167 对上 2.708 的照片 ⇒ 横向压扁 2.3 倍，这就是「回放拉伸」。

本件 = T27 全部内容（T26 几何 + LV 取景框 stub）+ 三套表 7:6 项 → 65:24。
65:24 按「宽撑满基准画布」取整：720→266 / 1008→372 / 1024→378。
7:6 是原厂隐藏画幅，真机从不使用 ⇒ 改它零副作用（若判读为「无效」，则这批表也不是来源）。
"""
import hashlib, json, struct, sys
from pathlib import Path

ROOT = Path(r"F:/User/OM-EM12-NEW")
sys.path.insert(0, r"F:/User/OM-EM12/em12-firmware/scripts")
from extract_block0 import parse_blocks, descramble, scramble  # noqa
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa

IB = 0x60021020
BASE_FW = str(ROOT / "OUT/01_FIRMWARE/v1.4.0/E125_v1.4.0_HUD.BIN")
OUT = str(ROOT / "OUT/02_LAB/E125_lab_t42_prev6_20261212.BIN")
PJ = str(ROOT / "OUT/02_LAB/E125_lab_t42_prev6_20261212.patch.json")

# ---- T26 部分（同 T27）----
WIN6 = 0x6050ACE8 + 6 * 6
ROW6_W = 0x60556CC4 + 46 * 5
ROW6_H = 0x60556E62 + 46 * 5
VREC, RULE = 0x4CF7AC, 0x47F618
NEW_LIST, NEW_MAP = 0x12C5E80, 0x12C5E90
VLIST_STOCK = [1, 3, 2, 4, 9]
MAP_STOCK = [(1, 1), (3, 3), (2, 2), (4, 4), (9, 9), (10, 1)]

# ---- T27 取景框部分 ----
LV = [
    (0x60B2F904, 0x608BB76B, 0x608BB798, 0x2C, bytes.fromhex("4228"), 0x2C, bytes.fromhex("422C")),
    (0x60B2F930, 0x608BB97B, 0x608BB9A8, 0x2C, bytes.fromhex("4228"), 0x2C, bytes.fromhex("422C")),
    (0x60B2F95C, 0x608BBD03, 0x608BBD30, 0x2C, bytes.fromhex("4224"), 0x2C, bytes.fromhex("4228")),
    (0x60B32554, 0x608C35F2, 0x608C360F, 0x2F, b"", 0x2E, b""),
    (0x60B32580, 0x608C36E8, 0x608C3705, 0x2F, b"", 0x2E, b""),
    (0x60B3B840, 0x608D2228, 0x608D2245, 0x2D, b"", 0x2C, b""),
    (0x60B3BD80, 0x608D4101, 0x608D411E, 0x2C, b"", 0x2D, b""),
    (0x60B4CEF4, 0x60911F2C, 0x60911F49, 0x24, b"", 0x2F, b""),
]
CAVE = 0x12C5F00
CAVE_LEN = 100
W, H = 640, 240

# ---- T33 新增：画幅→显示框 正表（三套基准的第 6 项 = 7:6）----
ROWTBL = [
    # (VA, 原值, 新值, 说明)
    (0x6021B1C4, (560, 480), (720, 266), "base720  7:6 -> 65:24"),
    (0x6021B1F8, (784, 672), (1008, 372), "base1008 7:6 -> 65:24"),
    (0x6021B22C, (896, 768), (1024, 378), "base1024 7:6 -> 65:24"),
]

# ---- T42 新增：输出尺寸表 asp6 的「档 6」= 内嵌预览图尺寸 ----
PREV_W = 0x60556CC4 + 46 * 5 + 2 * 6     # 0x60556DB6  = 896
PREV_H = 0x60556E62 + 46 * 5 + 2 * 6     # 0x60556F54  = 768
PREV_NEW = (1024, 384)                    # 65:24 按 16 对齐: round(1024*24/65/16)*16 = 384


def movi(op, val):
    return bytes([op, val & 0xFF, (val >> 8) & 0xFF])


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(bytes(b))[:n].cast("I")) & 0xFFFFFFFF


def check(x, m):
    if not x:
        raise SystemExit("FAIL: " + m)


def main():
    raw = open(BASE_FW, "rb").read()
    blocks = parse_blocks(raw)
    b0 = blocks[0]
    body = bytearray(descramble(b0["body"]) if b0["flags"] else b0["body"])
    orig = bytes(body)
    ranges = load_ranges(bytes(body))
    edits = []

    # ================= T26：几何 + 选择层 =================
    o = WIN6 - IB
    check(struct.unpack_from("<3H", body, o) == (4544, 3888, 1543), "win idx6")
    check_loaded(ranges, o, 4, "window idx6")
    edits.append((o, struct.pack("<HH", 5184, 1920), bytes(body[o:o + 4]), "win idx6 -> 5184x1920"))

    ow, oh = ROW6_W - IB, ROW6_H - IB
    check(struct.unpack_from("<H", body, ow)[0] == 4544, "row6 W")
    check(struct.unpack_from("<H", body, oh)[0] == 3888, "row6 H")
    check_loaded(ranges, ow, 2, "row6 W"); check_loaded(ranges, oh, 2, "row6 H")
    edits.append((ow, struct.pack("<H", 5184), bytes(body[ow:ow + 2]), "row6 W -> 5184"))
    edits.append((oh, struct.pack("<H", 1920), bytes(body[oh:oh + 2]), "row6 H -> 1920"))

    sid = struct.unpack_from("<H", body, VREC)[0]
    check(sid == 0x10E, "validator sid")
    ptr = struct.unpack_from("<I", body, VREC + 4)[0]
    cnt = struct.unpack_from("<H", body, VREC + 12)[0]
    check(cnt == 5 and list(body[ptr - IB:ptr - IB + 5]) == VLIST_STOCK, "validator stock")
    check(set(body[NEW_LIST:NEW_LIST + 6]) == {0xFF}, "list cave not free")
    check_loaded(ranges, NEW_LIST, 6, "list cave")
    edits.append((NEW_LIST, bytes(VLIST_STOCK + [6]), b"\xff" * 6, "validator list -> [1,3,2,4,9,6]"))
    edits.append((VREC + 4, struct.pack("<I", IB + NEW_LIST), bytes(body[VREC + 4:VREC + 8]), "validator ptr"))
    edits.append((VREC + 12, struct.pack("<H", 6), bytes(body[VREC + 12:VREC + 14]), "validator cnt -> 6"))

    cp = struct.unpack_from("<I", body, RULE)[0]
    cn = struct.unpack_from("<H", body, RULE + 4)[0]
    mp = struct.unpack_from("<I", body, RULE + 8)[0]
    mn = struct.unpack_from("<H", body, RULE + 12)[0]
    check((cn, mn) == (1, 6), "rule counts")
    check(list(body[cp - IB:cp - IB + 4]) == [0x2C, 0, 0, 0], "rule cond")
    got = [struct.unpack_from("<HH", body, mp - IB + 4 * k) for k in range(6)]
    check(got == MAP_STOCK, "rule map")
    new_map = b"".join(struct.pack("<HH", *e) for e in MAP_STOCK + [(6, 6)])
    check(set(body[NEW_MAP:NEW_MAP + len(new_map)]) == {0xFF}, "map cave not free")
    check_loaded(ranges, NEW_MAP, len(new_map), "map cave")
    edits.append((NEW_MAP, new_map, b"\xff" * len(new_map), "rule map +{6,6}"))
    edits.append((RULE + 8, struct.pack("<I", IB + NEW_MAP), bytes(body[RULE + 8:RULE + 12]), "rule map ptr"))
    edits.append((RULE + 12, struct.pack("<H", 7), bytes(body[RULE + 12:RULE + 14]), "rule map cnt -> 7"))

    # ================= T27 取景框层 =================
    check(set(body[CAVE:CAVE + CAVE_LEN]) == {0xFF}, "stub cave not free")
    check_loaded(ranges, CAVE, CAVE_LEN, "stub cave")
    addr = IB + CAVE
    stubs = []
    for i, (jt, case, tgt, wop, wst, hop, hst) in enumerate(LV):
        stub = movi(wop, W) + wst + movi(hop, H) + hst
        stub += bytes([0xDC]) + struct.pack("<i", tgt - (addr + len(stub)))
        off = addr - IB
        check(bytes(body[off:off + len(stub)]) == b"\xff" * len(stub), f"stub{i} overlap")
        check_loaded(ranges, off, len(stub), f"stub{i}")
        edits.append((off, stub, b"\xff" * len(stub), f"LV stub{i} 640x240 -> {tgt:#x}"))
        stubs.append(addr)
        addr += len(stub)
    check(addr - (IB + CAVE) <= CAVE_LEN, f"stubs {addr - IB - CAVE}B > {CAVE_LEN}")

    for i, (jt, case, tgt, *_) in enumerate(LV):
        off = jt - IB
        check(bytes(body[off:off + 4]) == struct.pack("<I", case), f"jt{i} != {case:#x}")
        check_loaded(ranges, off, 4, f"jt{i}")
        edits.append((off, struct.pack("<I", stubs[i]), bytes(body[off:off + 4]), f"jt{i}[0] -> stub"))

    # ================= T33：画幅→显示框 正表 =================
    for va, old, new, label in ROWTBL:
        off = va - IB
        check(struct.unpack_from("<HH", body, off) == old, f"{label}: got {struct.unpack_from('<HH', body, off)}")
        check_loaded(ranges, off, 4, label)
        edits.append((off, struct.pack("<HH", *new), bytes(body[off:off + 4]), label))

    # ================= T42：预览尺寸 = 输出表 asp6 档6 =================
    pw, ph = PREV_W - IB, PREV_H - IB
    check(struct.unpack_from("<H", body, pw)[0] == 896, "prev W != 896")
    check(struct.unpack_from("<H", body, ph)[0] == 768, "prev H != 768")
    check_loaded(ranges, pw, 2, "prev W"); check_loaded(ranges, ph, 2, "prev H")
    edits.append((pw, struct.pack("<H", PREV_NEW[0]), bytes(body[pw:pw + 2]), "prev size asp6 idx6 W 896->1024"))
    edits.append((ph, struct.pack("<H", PREV_NEW[1]), bytes(body[ph:ph + 2]), "prev size asp6 idx6 H 768->384"))

    spans = [(o2, len(n), l) for o2, n, _, l in edits]
    check_no_overlap(spans)
    for o2, new, old, label in edits:
        body[o2:o2 + len(new)] = new

    diff = [i for i in range(len(body)) if body[i] != orig[i]]
    print(f"    改动字节 {len(diff)}；stub 共 {addr - IB - CAVE}B / {CAVE_LEN}B")

    head, tail = bytearray(b0["head"]), bytearray(b0["tail"])
    h = bytearray(head); h[0x1C:0x20] = b"\0" * 4
    tb = bytearray(tail); tb[0x1C:0x20] = b"\0" * 4
    ck = (-(sum32(h) + sum32(bytes(body)) + sum32(tb))) & 0xFFFFFFFF
    tail[0x1C:0x20] = struct.pack("<I", ck)
    enc = scramble(bytes(body)) if b0["flags"] else bytes(body)
    out = bytearray()
    for i, blk in enumerate(blocks):
        out += (bytes(head) + enc + bytes(tail)) if i == 0 else (blk["head"] + blk["body"] + blk["tail"])
    check(len(out) == len(raw), "size")

    chk = parse_blocks(bytes(out))[0]
    ch = bytearray(chk["head"]); ch[0x1C:0x20] = b"\0" * 4
    cb = descramble(chk["body"]) if chk["flags"] else chk["body"]
    check(((sum32(ch) + sum32(cb) + sum32(chk["tail"])) & 0xFFFFFFFF) == 0, "checksum")
    check(struct.unpack_from("<3H", cb, WIN6 - IB) == (5184, 1920, 1543), "readback win6")
    for va, old, new, label in ROWTBL:
        check(struct.unpack_from("<HH", cb, va - IB) == new, f"readback {label}")
    check(struct.unpack_from("<H", cb, pw)[0] == PREV_NEW[0], "readback prev W")
    check(struct.unpack_from("<H", cb, ph)[0] == PREV_NEW[1], "readback prev H")

    open(OUT, "wb").write(out)
    json.dump({"base": BASE_FW, "out": OUT, "sha256": hashlib.sha256(out).hexdigest(),
               "t26": {"window_idx6": hex(WIN6), "row6": [hex(ROW6_W), hex(ROW6_H)],
                       "validator": hex(VREC), "rule": hex(RULE)},
               "lvbox": {"cave": hex(CAVE), "stub_bytes": addr - IB - CAVE, "W": W, "H": H,
                         "stubs": [hex(s) for s in stubs]},
               "rowtbl": [{"va": hex(va), "old": old, "new": new, "note": label} for va, old, new, label in ROWTBL],
               "edits": len(edits)},
              open(PJ, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"OK sha256 {hashlib.sha256(out).hexdigest()}")


if __name__ == "__main__":
    main()
