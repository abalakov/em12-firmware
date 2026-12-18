# -*- coding: utf-8 -*-
"""方案B 可行性审计（只读，不产出固件）

对给定 E125 固件：
 1. 解析 section 表（9 段）→ 已装载 body 区间 + 运行 VA
 2. 在已装载区内扫连续 0xFF 空腔（>=256B）
 3. 对每个空腔统计全 body 中指向其 VA 区间的 u32 立即数引用数（安全判据）
 4. 枚举 body 内所有 RIFF/WAVE 槽（可复用音源仓）及其格式/大小

用法： python plan_b_audit.py <fw.bin> [--min-gap 256]
"""
import sys, os, struct, json

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'OUT', '00_DELIVERY', 'v1.4.0', 'CONSTRUCTION'))
import olyfw

IB = 0x60021020
SEC_JT = 0x6004354C
SEC_TABLE = 0x60027450


def sections(body):
    ends = []
    for i in range(9):
        c = struct.unpack_from('<I', body, SEC_JT - IB + 4 * i)[0] - IB
        ends.append(struct.unpack_from('<I', body, c + 2)[0] - IB)
    tbl = SEC_TABLE - IB
    out = []
    for i in range(9):
        w0, w1, w2 = struct.unpack_from('<III', body, tbl + i * 12)
        out.append({'name': f'sec{i+1}', 'lo': w0 - IB, 'hi': ends[i],
                    'va': w0, 'w1': w1, 'w2': w2})
    return out


def ff_runs(body, lo, hi, minlen):
    runs = []
    i = lo
    while i < hi:
        if body[i] == 0xFF:
            j = i
            while j < hi and body[j] == 0xFF:
                j += 1
            if j - i >= minlen:
                runs.append((i, j))
            i = j
        else:
            i += 1
    return runs


def ref_scan(body, ranges):
    """返回 {range_idx: (不同地址数, 引用处数)}"""
    stat = {k: [set(), 0] for k in range(len(ranges))}
    n = len(body) - len(body) % 4
    words = memoryview(body)[:n].cast('I')
    bounds = [(lo, hi, k) for k, (lo, hi) in enumerate(ranges)]
    for w in words:
        for lo, hi, k in bounds:
            if lo <= w < hi:
                stat[k][1] += 1
                if len(stat[k][0]) < 4000:
                    stat[k][0].add(w)
    return {k: (len(v[0]), v[1]) for k, v in stat.items()}


def wav_slots(body):
    slots = []
    i = 0
    n = len(body)
    while True:
        i = body.find(b'RIFF', i)
        if i < 0 or i + 12 > n:
            break
        if body[i + 8:i + 12] == b'WAVE':
            riff_sz = struct.unpack_from('<I', body, i + 4)[0]
            # 解析 fmt / data
            p = i + 12
            fmt = None
            data = None
            while p + 8 <= min(n, i + 8 + riff_sz):
                cid = bytes(body[p:p + 4])
                csz = struct.unpack_from('<I', body, p + 4)[0]
                if cid == b'fmt ' and p + 8 + 16 <= n:
                    af, ch, sr, br, ba, bits = struct.unpack_from('<HHIIHH', body, p + 8)
                    fmt = dict(af=af, ch=ch, sr=sr, bits=bits)
                elif cid == b'data':
                    data = (p + 8, csz)
                if csz % 2:
                    csz += 1
                p += 8 + csz
            slots.append(dict(off=i, size=8 + riff_sz, fmt=fmt, data=data))
            i += 12
        else:
            i += 4
    return slots


def main():
    fw = sys.argv[1]
    min_gap = 256
    if '--min-gap' in sys.argv:
        min_gap = int(sys.argv[sys.argv.index('--min-gap') + 1])
    raw = open(fw, 'rb').read()
    blocks, _end = olyfw.walk(raw)
    body = bytes(blocks[0].body)
    print(f'file      : {fw}')
    print(f'size      : {len(raw)}  body: {len(body)}')
    secs = sections(body)
    print('\n== sections (loaded body ranges) ==')
    for s in secs:
        print(f"  {s['name']}  body 0x{s['lo']:08X}..0x{s['hi']:08X}  "
              f"({s['hi']-s['lo']:>9} B)  VA 0x{s['va']:08X}")
    print('\n== FF gaps in loaded sections (>= %d B) ==' % min_gap)
    gaps = []
    for s in secs:
        for (a, b) in ff_runs(body, s['lo'], s['hi'], min_gap):
            gaps.append((a, b, s['name']))
    gaps.sort(key=lambda t: -(t[1] - t[0]))
    total = sum(b - a for a, b, _ in gaps)
    print(f'  total {total} B in {len(gaps)} runs')
    for a, b, nm in gaps[:25]:
        print(f'  {nm}  body 0x{a:08X}..0x{b:08X}  {b-a:>7} B  VA 0x{a+IB:08X}')
    if len(gaps) > 25:
        print(f'  ... {len(gaps)-25} more')

    # 引用统计：只对前 12 大空腔
    top = gaps[:12]
    ranges = [(a + IB, b + IB) for a, b, _ in top]
    print('\n== u32 immediate refs into those gaps ==')
    st = ref_scan(body, ranges) if ranges else {}
    for k, (a, b, nm) in enumerate(top):
        nd, nr = st.get(k, (0, 0))
        print(f'  body 0x{a:08X}..0x{b:08X} ({b-a:>6} B)  distinct={nd:<5} refs={nr}')

    print('\n== WAV slots in body ==')
    slots = wav_slots(body)
    print(f'  count {len(slots)}')
    for s in slots:
        f = s['fmt'] or {}
        dsz = s['data'][1] if s['data'] else 0
        print(f"  body 0x{s['off']:08X}  RIFF {s['size']:>8} B  data {dsz:>8} B  "
              f"{f.get('sr')}Hz/{f.get('bits')}bit/{f.get('ch')}ch")


if __name__ == '__main__':
    main()
