# -*- coding: utf-8 -*-
"""方案B（电子快门音 + 菜单开关）— 基于 v1.4.5-XPAN 的重建版

与 v1.0.24–v1.0.28 的区别（这就是方案B 的全部意义）：
  **不动 section 表**。整套运行时（42,513 B）+ 快门音 WAV（34,604 B）
  整体搬进 sec5 的一个 4 s 诊断测试音槽，靠重定位把 226 处绝对引用改到新址。

基线：OUT/00_DELIVERY/v1.4.5/E125_v1.4.5_XPAN.BIN  (c2bb3e09…)
来源：em12-firmware/patches/E125_v1.0.26_SHUTTER_SAFE.patch.json
      （30 个注入块 + 32 个原地站点；原地站点在 v1.4.5 上逐字节 32/32 匹配）

用法：
  python build_plan_b_v145.py [--slot 56] [--out <bin>] [--dry]
"""
import argparse
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'OUT', '00_DELIVERY', 'v1.4.0', 'CONSTRUCTION'))
import olyfw  # noqa: E402

IB = 0x60021020
BASE = os.path.join(ROOT, 'OUT', '00_DELIVERY', 'v1.4.5', 'E125_v1.4.5_XPAN.BIN')
SRC = os.path.join(ROOT, 'em12-firmware', 'patches', 'E125_v1.0.26_SHUTTER_SAFE.patch.json')

# 注入区原址（v1.0.26 的 sec2 扩展区，真机上是被 AF/IS 使用的 DRAM）
OLD_SPAN = (0x60257590, 0x6026532C)      # VA
OLD_SPAN_BODY = (0x00236570, 0x0024430C)  # body

# 音源槽（sec5 的 4 s 诊断测试音，body 偏移；VA = body + IB）
# slot56: body 0x00A7C76A / RIFF 2,304,044 B / data 2,304,000 B / 96000Hz 24bit 2ch
SLOTS = {
    56: dict(body=0x00A7C76A, riff=2304044, data=2304000, fmt='96000Hz/24bit/2ch'),
    55: dict(body=0x00A7C61E, riff=1152044, data=1152000, fmt='96000Hz/24bit/1ch'),
    13: dict(body=0x00A7768F, riff=44144, data=44100, fmt='11025Hz/8bit/1ch'),
}
DATA_HDR = 0x2C          # RIFF(12) + fmt(24) + data 头(8)
SEC_JT = 0x6004354C
SEC_TABLE = 0x60027450


def sha(b):
    return hashlib.sha256(b).hexdigest()


def sections(body):
    ends = []
    for i in range(9):
        c = struct.unpack_from('<I', body, SEC_JT - IB + 4 * i)[0] - IB
        ends.append(struct.unpack_from('<I', body, c + 2)[0] - IB)
    tbl = SEC_TABLE - IB
    out = []
    for i in range(9):
        w0, w1, w2 = struct.unpack_from('<III', body, tbl + i * 12)
        out.append((f'sec{i+1}', w0 - IB, ends[i], w0))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--slot', type=int, default=56)
    ap.add_argument('--out', default=os.path.join(
        ROOT, 'OUT', '02_LAB', 'E125_lab_planB_v145.BIN'))
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()

    raw = open(BASE, 'rb').read()
    blocks, end = olyfw.walk(raw)
    assert end == len(raw), 'walk 未覆盖整个文件'
    base_body = bytes(blocks[0].body)
    print(f'base  : {os.path.basename(BASE)}  sha={sha(raw)[:16]}  body={len(base_body)}')

    src = json.load(open(SRC, encoding='utf-8'))
    pats = src['patches']

    # ---- 1. 取 v1.0.26 的注入区整段（含 30 块 + 间隙 + WAV）----
    # 该段在原固件里的字节 = 30 个 after 拼接（间隙保留 FF）
    span_len = OLD_SPAN_BODY[1] - OLD_SPAN_BODY[0]
    span = bytearray(b'\xFF' * span_len)
    inj = []
    for p in pats:
        off = int(p['decoded_body_offset'], 16)
        if OLD_SPAN_BODY[0] <= off < OLD_SPAN_BODY[1]:
            b = bytes.fromhex(p['after'])
            span[off - OLD_SPAN_BODY[0]:off - OLD_SPAN_BODY[0] + len(b)] = b
            inj.append((off, len(b), p['label']))
    inj.sort()
    n_bytes = sum(l for _, l, _ in inj)
    print(f'inject: {len(inj)} 块 / {n_bytes} B 有效，跨度 {span_len} B')

    # ---- 2. 选槽 + 定新基址（4 字节对齐，落在 data 区内）----
    slot = SLOTS[a.slot]
    new_body = slot['body'] + DATA_HDR
    new_body = (new_body + 3) & ~3
    new_va = new_body + IB
    assert new_body + span_len <= slot['body'] + DATA_HDR + slot['data'], '槽装不下'
    delta = new_va - OLD_SPAN[0]
    print(f'slot  : {a.slot} ({slot["fmt"]}, data {slot["data"]} B)')
    print(f'new   : body 0x{new_body:08X}  VA 0x{new_va:08X}  delta 0x{delta:X}')
    print(f'end   : VA 0x{new_va + span_len:08X} (槽 data 末 0x{slot["body"] + DATA_HDR + slot["data"] + IB:08X})')

    # ---- 3. 落盘：整段搬运 ----
    plain = bytearray(base_body)
    plain[new_body:new_body + span_len] = span

    # ---- 4. 原地站点（32 个；不含 sec2 扩表那条）----
    inplace = []
    for p in pats:
        off = int(p['decoded_body_offset'], 16)
        if OLD_SPAN_BODY[0] <= off < OLD_SPAN_BODY[1]:
            continue
        if off == 0x643C:
            print('  skip  sec2 start extended（段表一律不动）')
            continue
        before = bytes.fromhex(p['before'])
        after = bytes.fromhex(p['after'])
        cur = bytes(plain[off:off + len(before)])
        assert cur == before, f'{p["label"]}: 基线字节不符\n cur={cur.hex()}\n exp={before.hex()}'
        plain[off:off + len(after)] = after
        inplace.append((off, len(after), p['label']))
    print(f'inplace: {len(inplace)} 个站点已打')

    # ---- 5. 重定位 ----
    #  (a) rel32：CALL(0xdd,7B) / JMP(0xdc,5B) —— 存的是相对位移，字扫描抓不到
    #  (b) imm32 / 数据指针：4 字节字扫描（含原地站点前后各扩 4 B）
    sys.path.insert(0, os.path.join(ROOT, 'OUT', '08_WORK'))
    import mn10300dis as DIS

    hits = []
    span_lo, span_hi = new_va, new_va + span_len
    old_lo, old_hi = OLD_SPAN

    def reloc_rel32(buf, old_off, ln, where):
        """blob 已整体搬到新址（源地址也平移了 delta）。

        两条规则，方向相反：
          - 目标在旧区内：源与目标同步平移 => 相对位移 **不变**（不写）。
          - 目标在旧区外（原生函数）：目标不动、源已平移 => 位移 **减去 delta**。
        """
        n = 0
        new_off = new_body + (old_off - OLD_SPAN_BODY[0])
        blob = bytes(buf[new_off:new_off + ln])
        base_old = old_off + IB          # 该块在原固件里的 VA
        for (va, rawb, txt) in DIS.walk(blob, 0, base=base_old):
            if 'UNCERTAIN' in txt:
                break
            k = va - base_old
            if blob[k] not in (0xDC, 0xDD):
                continue
            disp = struct.unpack_from('<i', blob, k + 1)[0]
            tgt = va + disp
            if old_lo <= tgt < old_hi:
                continue                  # 刚性平移，位移不变
            struct.pack_into('<i', buf, new_off + k + 1, disp - delta)
            hits.append((new_off + k + 1, tgt, tgt, where + ':rel32-ext'))
            n += 1
        return n

    n_rel = 0
    for off, ln, lab in inj:
        n_rel += reloc_rel32(plain, off, ln, lab)
    # 原地站点的 JMP/CALL 前缀
    for off, ln, lab in inplace:
        if plain[off] in (0xDC, 0xDD):
            disp = struct.unpack_from('<i', plain, off + 1)[0]
            tgt = (off + IB) + disp
            if old_lo <= tgt < old_hi:
                struct.pack_into('<i', plain, off + 1, disp + delta)
                hits.append((off + 1, tgt, tgt + delta, lab + ':rel32'))
                n_rel += 1
    print(f'reloc : rel32 {n_rel} 处')

    def fix(buf, lo, hi, where, extend_lo=0, extend_hi=0):
        n = 0
        for k in range(lo - extend_lo, hi + extend_hi - 3):
            if k < 0 or k + 4 > len(buf):
                continue
            v = struct.unpack_from('<I', buf, k)[0]
            if old_lo <= v < old_hi:
                nv = v + delta
                assert span_lo <= nv < span_hi
                struct.pack_into('<I', buf, k, nv)
                hits.append((k, v, nv, where))
                n += 1
        return n

    n_inj = fix(plain, new_body, new_body + span_len, 'inject')
    n_site = 0
    for off, ln, lab in inplace:
        n_site += fix(plain, off, off + ln, lab, extend_lo=4, extend_hi=4)
    print(f'reloc : imm32 注入段 {n_inj} 处 + 原地站点 {n_site} 处')
    print(f'reloc : 合计 {len(hits)} 处')
    for k, v, nv, w in hits:
        print(f'        [{w}] body 0x{k:08X}: 0x{v:08X} -> 0x{nv:08X}')

    # ---- 6. 残留引用复查：整块 body 里还有没有指向旧区的引用 ----
    resid_w = []
    for k in range(0, len(plain) - 3):
        v = struct.unpack_from('<I', plain, k)[0]
        if old_lo <= v < old_hi:
            resid_w.append(k)
    resid_j = []
    for k in range(0, len(plain) - 4):
        if plain[k] in (0xDC, 0xDD):
            disp = struct.unpack_from('<i', plain, k + 1)[0]
            if old_lo <= (k + IB) + disp < old_hi:
                resid_j.append(k)
    print(f'resid : 指向旧区的 u32 {len(resid_w)} 处 / rel32 {len(resid_j)} 处'
          f'（预期：原厂代码引用旧区 RAM，属正常；本方案不再占用该 RAM）')
    for k in resid_w[:6]:
        print(f'         [word] body 0x{k:08X} = 0x{struct.unpack_from("<I", plain, k)[0]:08X}')
    for k in resid_j[:6]:
        print(f'         [jmp/call] body 0x{k:08X}')

    # ---- 7. 闸门 ----
    secs = sections(plain)
    def sec_of(off):
        for nm, lo, hi, _va in secs:
            if lo <= off < hi:
                return nm, hi
        return None, None
    nm, hi = sec_of(new_body)
    assert nm == 'sec5', f'注入段不在 sec5: {nm}'
    assert new_body + span_len <= hi, '注入段越 sec5 上界'
    # 段表未动
    assert bytes(plain[0x643C:0x643C + 12]) == bytes(base_body[0x643C:0x643C + 12]), '段表被改'
    # HUD cave 未被碰
    assert bytes(plain[0x236564:0x2367E0]) == bytes(base_body[0x236564:0x2367E0]), 'HUD cave 被改'
    # 注入段之外除声明站点外无差异
    touched = set()
    for off, ln, _ in inplace:
        touched.update(range(off, off + ln))
    diff = [i for i in range(len(plain))
            if plain[i] != base_body[i] and i not in touched
            and not (new_body <= i < new_body + span_len)]
    print(f'check : 意外差异 {len(diff)} 处' + (f' 首 0x{diff[0]:08X}' if diff else ''))
    assert not diff, '存在未声明差异'

    # ---- 7. 写出 ----
    if a.dry:
        print('dry-run：不写文件')
        return
    blk0 = blocks[0].rebuild(bytes(plain))
    out = blk0 + b''.join(b.rebuild(b.body) for b in blocks[1:])
    assert len(out) == len(raw)
    chk, _ = olyfw.walk(out)
    for i, b in enumerate(chk):
        assert b.checksum_ok(), f'块{i} 校验失败'
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    open(a.out, 'wb').write(out)

    pj = {
        'format': 'e125-fw-byte-patches/1',
        'version': 'lab-planB-v145',
        'feature': '电子快门音（菜单开关）+ v1.4.5-XPAN，section 表零改动',
        'base': {'file': os.path.basename(BASE), 'sha256': sha(raw)},
        'output': {'file': os.path.basename(a.out), 'sha256': sha(out), 'size': len(out)},
        'block': 0,
        'relocation': {
            'old_span_va': f'0x{OLD_SPAN[0]:08X}..0x{OLD_SPAN[1]:08X}',
            'new_span_va': f'0x{new_va:08X}..0x{new_va + span_len:08X}',
            'delta': f'0x{delta:X}', 'refs_fixed': n_inj + n_site,
            'slot': a.slot, 'slot_fmt': slot['fmt'],
        },
        'inplace_sites': [{'offset': f'0x{o:08X}', 'len': l, 'label': lab}
                          for o, l, lab in inplace],
        'notes': [
            'section 表未改（sec2 仍从 0x28CFE0 起）',
            '注入段落在 sec5 的 4 s 诊断测试音槽内，该档维修音频诊断会失真',
            '未真机验证：不得据此声称能出声',
        ],
    }
    open(os.path.splitext(a.out)[0] + '.patch.json', 'w', encoding='utf-8').write(
        json.dumps(pj, ensure_ascii=False, indent=1))
    print(f'\nout   : {a.out}')
    print(f'sha   : {sha(out)}')


if __name__ == '__main__':
    main()
