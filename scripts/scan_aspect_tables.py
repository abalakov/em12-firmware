#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 OM-3 `firmware/crop.py` c3 的算法，扫描 E125 固件里所有"每画幅一行"的尺寸表。

算法（照抄 crop.py）：
  一张表 = 9 行，行 k 的比例依次为 4:3, 3:2, 16:9, 1:1, 5:4, 7:6, 6:5, 7:5, 3:4
  容差 abs(w/h - r) < 0.03*r
  支持三种格式：
    4B/行  (w, h)
    6B/行  (w, h, code)
    8B/行  {u16 id, 0, w, h}   （id 依次 1..9）

用法：
  python OUT/08_WORK/scan_aspect_tables.py [body.bin]

输出：每张表的地址、格式、9 行原值；并标出 E125 上已经改过的那些。
"""
import struct, sys, os

RATIOS = (4 / 3, 3 / 2, 16 / 9, 1.0, 5 / 4, 7 / 6, 6 / 5, 7 / 5, 3 / 4)
TOL = 0.03
IB = 0x60021020   # 数据基址：表在数据空间

# E125 上已经动过的位置（VA），用于对照
DONE = {
    0x6021B1B0: "T33 A表 720 基准",
    0x6021B1E4: "T33 A表 1008 基准",
    0x6021B218: "T33 A表 1024 基准",
    0x60B38540: "T28-T32 B表第一组",
    0x60B38590: "T30/T37 B表第二组",
    0x6054D320: "T35/T36 D表（显示矩形 12B）",
    0x6053C050: "T39 4B 表",
    0x602800AC: "C表(死区,不在装载段)",
}


def ok_row(w, h, r):
    return h and abs(w / h - r) < TOL * r


def scan(b):
    n = len(b)
    out = []
    for off in range(0, n - 9 * 8, 2):
        # 格式 1: 4B (w,h)
        rows = [struct.unpack_from('<HH', b, off + 4 * k) for k in range(9)]
        if all(ok_row(w, h, RATIOS[k]) for k, (w, h) in enumerate(rows)):
            out.append((off, 4, rows))
            continue
        # 格式 3: 8B {id,0,w,h}
        rows8 = [struct.unpack_from('<4H', b, off + 8 * k) for k in range(9)]
        if [r[0] for r in rows8] == [1, 2, 3, 4, 5, 6, 7, 8, 9] and all(ok_row(r[2], r[3], RATIOS[k]) for k, r in enumerate(rows8)):
            out.append((off, 8, [(r[2], r[3]) for r in rows8]))
            continue
        # 格式 2: 6B (w,h,code)
        rows6 = [struct.unpack_from('<3H', b, off + 6 * k) for k in range(9)]
        if all(ok_row(r[0], r[1], RATIOS[k]) for k, r in enumerate(rows6)):
            out.append((off, 6, [(r[0], r[1]) for r in rows6]))
    return out


def main():
    p = sys.argv[1] if len(sys.argv) > 1 else r"F:/User/OM-EM12-NEW/OUT/08_WORK/_b0_tmp.bin"
    b = open(p, 'rb').read()
    print(f"扫描 {p}（{len(b):,} B）…")
    res = scan(b)
    print(f"命中 {len(res)} 张表\n")
    # 合并重叠（4B 扫描会在一张表内多处命中）
    merged = []
    for off, stride, rows in res:
        if merged and off - merged[-1][0] < 9 * stride:
            continue
        merged.append((off, stride, rows))
    print(f"去重后 {len(merged)} 张\n")
    for off, stride, rows in merged:
        va = IB + off
        tag = DONE.get(va, "")
        print(f"  body 0x{off:06X}  VA 0x{va:08X}  {stride}B/行  {tag}")
        print("      " + "  ".join(f"{w}x{h}" for w, h in rows))
    print()
    print("=== 未改动过的（候选）===")
    for off, stride, rows in merged:
        va = IB + off
        if va not in DONE:
            hi = max(rows[0][0], rows[2][0])       # 该表里 4:3 与 16:9 的较大宽度
            h65 = int(round(hi * 24 / 65 / 16)) * 16
            print(f"  VA 0x{va:08X}  {stride}B/行  第6行原值 {rows[5]}  建议 -> {hi}x{h65}")


if __name__ == "__main__":
    main()
