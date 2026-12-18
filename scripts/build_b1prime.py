# -*- coding: utf-8 -*-
"""B1′ 装配器：免菜单极简快门音 stub（只验"能不能响"）

落点：sec1 尾部空腔 body 0x236680..0x2367E0（352 B，u32 引用 = 0）
内容：hook（替 capture normal）+ init（malloc/fopen/fread）+ worker（重定位）+ state + 路径串
PCM：从卡读（C:\\SHUTTER.WAV），不占固件空间
只挂 normal（单张）；fast/连拍保持原生（无声），这是验证版的取舍

用法: python build_b1prime.py [--dry]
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
sys.path.insert(0, os.path.join(ROOT, 'OUT', '08_WORK'))
import olyfw              # noqa: E402
import mn10300dis as DIS  # noqa: E402

IB = 0x60021020
BASE = os.path.join(ROOT, 'OUT', '00_DELIVERY', 'v1.4.6', 'E125_v1.4.6_XPAN.BIN')
SRC28 = os.path.join(ROOT, 'em12-firmware', 'firmware', 'E125_v1.0.28_SHUTTER_FIX.BIN')

CAVE = 0x00236680          # body；VA 0x602576A0；352 B（state+path+code）
CAVE_LEN = 352
CAVE2 = 0x00235F01         # body；VA 0x60256F21；175 B（worker）
CAVE2_LEN = 175

N_GETTER = 0x6083E234
N_PLAY = 0x6083E674
N_MALLOC = 0x6002329A
N_FOPEN = 0x6062CE6A
N_FREAD = 0x6062CFF9
N_FCLOSE = 0x6062CE73
N_CAPTURE_N = 0x6086BB1D

SITE_N = 0x0084E28A
SITE_WORKER = 0x00104108

PCM_LEN = 34816
PATH = b'C:\\SHUTTER.WAV\x00'      # 15 B
MODE = b'r\x00'


class Asm:
    def __init__(self, va):
        self.va, self.b, self.log = va, bytearray(), []

    @property
    def pc(self):
        return self.va + len(self.b)

    def e(self, raw, text):
        self.b += raw
        self.log.append((self.pc - len(raw), bytes(raw), text))
        return self

    def addsp(self, n):
        return self.e(bytes([0xF8, 0xFE, n & 0xFF]), f'ADD sp,#{n}')

    def st(self, reg, off):
        return self.e(bytes([{'d0': 0x42, 'd1': 0x46, 'a0': 0x43, 'a1': 0x47}[reg], off]),
                      f'MOV {reg},(sp+{off})')

    def ld(self, reg, off):
        return self.e(bytes([{'d0': 0x58, 'd1': 0x59, 'a0': 0x5C, 'a1': 0x5D}[reg], off]),
                      f'MOV (sp+{off}),{reg}')

    def call(self, tgt, mask, frame):
        return self.e(b'\xDD' + struct.pack('<i', tgt - self.pc) + bytes([mask, frame]),
                      f'CALL 0x{tgt:08X}')

    def rets(self, mask, frame):
        return self.e(bytes([0xDF, mask, frame]), f'RETS')

    def mov_imm32(self, reg, v):
        op = {'d0': 0xCC, 'd1': 0xCD, 'a0': 0xDC, 'a1': 0xDD}[reg]
        return self.e(bytes([0xFC, op]) + struct.pack('<I', v), f'MOV #{v}, {reg}')

    def mov_imm8(self, reg, v):
        return self.e(bytes([{'d1': 0x85, 'a1': 0x95, 'a0': 0x90, 'd0': 0x2C}[reg], v]),
                      f'MOV #{v},{reg}')

    def mov_imm16_d0(self, v):
        return self.e(bytes([0x2C]) + struct.pack('<H', v), f'MOV {v},d0')

    def clr_d1(self):
        return self.e(b'\x04', 'CLR d1')

    def cmp0(self, reg):
        return self.e(bytes([{'d0': 0xA0, 'a0': 0xB0}[reg], 0]), f'CMP #0,{reg}')

    def cmp1_d0(self):
        return self.e(b'\xA0\x01', 'CMP #1,d0')

    def ld_abs_d0(self, va):
        return self.e(b'\xFC\xA4' + struct.pack('<I', va), f'MOV (0x{va:08X}),d0')

    def st_abs_d0(self, va):
        return self.e(b'\xFC\x81' + struct.pack('<I', va), f'MOV d0,(0x{va:08X})')

    def mov_rr(self, dst, src):
        r = {'d0': 0, 'd1': 1, 'd2': 2, 'd3': 3, 'a0': 4, 'a1': 5, 'a2': 6, 'a3': 7}
        return self.e(bytes([0x80 | (r[dst] << 3) | r[src]]), f'MOV {src},{dst}')

    def branch(self, op, target, at):
        disp = target - at
        assert -128 <= disp <= 127, f'{op} 位移 {disp} 越界'
        self.b[at - self.va + 1] = disp & 0xFF

    def placeholder_branch(self, op, text):
        at = self.pc
        self.e(bytes([op, 0]), text)
        return at


def verify(asm):
    out = DIS.walk(bytes(asm.b), 0, base=asm.va)
    bad = []
    for i, (a, raw, txt) in enumerate(out):
        if i >= len(asm.log):
            break
        want = asm.log[i][2].split()[0]
        got = txt.split()[0]
        if want != got:
            bad.append((a, want, txt))
    print(f'  asm verify: {len(out)} 条 / {len(asm.log)} 条, 不符 {len(bad)}')
    for a, w, g in bad[:6]:
        print(f'    0x{a:08X} 期望 {w} -> {g}')
    return not bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'OUT', '02_LAB', 'E125_lab_B1prime_v146.BIN'))
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()

    raw = open(BASE, 'rb').read()
    blocks, _ = olyfw.walk(raw)
    body = bytearray(blocks[0].body)
    base_body = bytes(body)
    print(f'base : {os.path.basename(BASE)} sha={hashlib.sha256(raw).hexdigest()[:16]}')

    sb, _ = olyfw.walk(open(SRC28, 'rb').read())
    WORKER = bytes(sb[0].body)[0x236D70:0x236D70 + 85]

    va = CAVE + IB
    ST = va + 0x00          # state: bank 表 3×16 + volume + ready（64 B）
    PATH_VA = va + 0x40     # 路径串（17 B）
    CODE_VA = va + 0x54     # 代码

    asm = Asm(CODE_VA)

    # ---------------- hook ----------------
    asm.addsp(-28)
    asm.st('d0', 4); asm.st('d1', 8); asm.st('a0', 12); asm.st('a1', 16)
    asm.ld_abs_d0(ST + 0x34)          # ready
    asm.cmp1_d0()
    l_play = asm.placeholder_branch(0xC8, 'BEQ L_play')   # BEQ
    # ---- init ----
    asm.mov_imm32('d0', PCM_LEN)
    asm.call(N_MALLOC, 0x00, 0x04)
    asm.cmp0('a0')
    init_fail = asm.placeholder_branch(0xC8, 'BEQ L_play')
    asm.st('a0', 20)                  # buf
    asm.mov_imm32('a0', PATH_VA)
    asm.mov_imm32('a1', PATH_VA + len(PATH))
    asm.call(N_FOPEN, 0x00, 0x04)
    asm.st('a0', 24)                  # handle
    asm.cmp0('a0')
    init_fail2 = asm.placeholder_branch(0xC8, 'BEQ L_play')
    asm.ld('a0', 20)                  # buf
    asm.mov_imm16_d0(1)               # count
    asm.mov_imm32('d1', PCM_LEN)      # len
    asm.ld('a1', 24)                  # handle
    asm.call(N_FREAD, 0xF0, 0x18)
    asm.ld('a0', 24)
    asm.call(N_FCLOSE, 0x00, 0x04)
    asm.ld('d0', 20)
    asm.st_abs_d0(ST + 0x00)          # bank0.ptr
    asm.mov_imm32('d0', PCM_LEN)
    asm.st_abs_d0(ST + 0x04)          # bank0.len
    asm.mov_imm16_d0(1)
    asm.st_abs_d0(ST + 0x34)          # ready = 1
    # ---- L_play ----
    l_play_va = asm.pc
    asm.addsp(-16)
    asm.clr_d1()
    asm.st('d1', 4); asm.st('d1', 8)
    asm.call(N_GETTER, 0x00, 0x04)
    asm.cmp0('a0')
    l_skip = asm.placeholder_branch(0xC8, 'BEQ L_skip')
    asm.mov_imm16_d0(32766)
    asm.mov_imm8('d1', 100)
    asm.mov_imm8('a1', 0)
    asm.call(N_PLAY, 0xF0, 0x24)
    l_skip_va = asm.pc
    asm.addsp(16)
    asm.ld('d0', 4); asm.ld('d1', 8); asm.ld('a0', 12); asm.ld('a1', 16)
    asm.addsp(28)
    asm.call(N_CAPTURE_N, 0xF0, 0x1C)
    asm.rets(0x20, 0x14)

    for at, tgt in ((l_play, l_play_va), (init_fail, l_play_va),
                    (init_fail2, l_play_va), (l_skip, l_skip_va)):
        asm.branch(0xC8, tgt, at)

    code = bytes(asm.b)
    print(f'code : 0x{CODE_VA:08X}..0x{CODE_VA+len(code):08X}  ({len(code)} B)')
    if not verify(asm):
        print('  !! 汇编自检失败，停止')
        return

    # worker 重定位（3 处绝对地址）
    w = bytearray(WORKER)
    for old, new, name in ((0x6025A590, ST + 0x30, 'volume'),
                           (0x6025A630, ST + 0x00, 'bank'),
                           (0x6025A690, ST + 0x34, 'ready')):
        n, k = 0, 0
        while True:
            k = bytes(w).find(struct.pack('<I', old), k)
            if k < 0:
                break
            struct.pack_into('<I', w, k, new)
            n += 1; k += 4
        print(f'  worker {name}: {n} 处')
    worker_va = CAVE2 + IB
    need = (CODE_VA + len(code)) - va
    print(f'cave1: 用 {need} B / {CAVE_LEN} B  (state@0x{ST:08X} path@0x{PATH_VA:08X} code@0x{CODE_VA:08X})')
    print(f'cave2: worker {len(w)} B / {CAVE2_LEN} B  @0x{worker_va:08X}')
    assert need <= CAVE_LEN, 'cave1 装不下'
    assert len(w) <= CAVE2_LEN, 'cave2 装不下'

    if a.dry:
        print('dry-run，未写文件')
        return

    # 落盘
    body[CODE_VA - IB:CODE_VA - IB + len(code)] = code
    body[CAVE2:CAVE2 + len(w)] = bytes(w)
    body[PATH_VA - IB:PATH_VA - IB + len(PATH)] = PATH
    body[PATH_VA - IB + len(PATH):PATH_VA - IB + len(PATH) + 2] = MODE
    # state 清零 + volume=0 + ready=0
    st_off = ST - IB
    body[st_off:st_off + 0x40] = b'\x00' * 0x40

    # capture normal 站点：JMP hook + 3 NOP
    disp = CODE_VA - (SITE_N + IB)
    patched = b'\xDC' + struct.pack('<i', disp) + b'\xCB\xCB\xCB'
    assert len(patched) == 8
    assert bytes(body[SITE_N:SITE_N + 8]) == bytes.fromhex('cd73c8f01cdf2014'), '站点字节不符'
    body[SITE_N:SITE_N + 8] = patched
    # worker 站点
    d2 = worker_va - (SITE_WORKER + IB)
    wp = b'\xDC' + struct.pack('<i', d2) + b'\xCB'
    assert bytes(body[SITE_WORKER:SITE_WORKER + 6]) == bytes.fromhex('92821e800289'), 'worker 站点字节不符'
    body[SITE_WORKER:SITE_WORKER + 6] = wp

    # 闸门
    assert bytes(body[0x643C:0x643C + 12]) == bytes(base_body[0x643C:0x643C + 12]), '段表被改'
    assert bytes(body[0x236564:0x236564]) == b'', ''
    diff = [i for i in range(len(body)) if body[i] != base_body[i]]
    allowed = set(range(CODE_VA - IB, CODE_VA - IB + len(code))) | \
        set(range(CAVE2, CAVE2 + len(w))) | \
        set(range(PATH_VA - IB, PATH_VA - IB + len(PATH) + 2)) | \
        set(range(st_off, st_off + 0x40)) | set(range(SITE_N, SITE_N + 8)) | \
        set(range(SITE_WORKER, SITE_WORKER + 6))
    extra = [i for i in diff if i not in allowed]
    print(f'check: 差异 {len(diff)} 处, 未声明 {len(extra)} 处' + (f' 首 0x{extra[0]:08X}' if extra else ''))
    assert not extra

    blk0 = blocks[0].rebuild(bytes(body))
    out = blk0 + b''.join(b.rebuild(b.body) for b in blocks[1:])
    chk, _ = olyfw.walk(out)
    assert all(b.checksum_ok() for b in chk), '校验失败'
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    open(a.out, 'wb').write(out)

    pj = {'format': 'e125-fw-byte-patches/1', 'version': 'lab-B1prime-v146',
          'feature': '免菜单极简快门音（只验能不能响），PCM 走卡，段表零改动',
          'base': {'file': os.path.basename(BASE), 'sha256': hashlib.sha256(raw).hexdigest()},
          'output': {'file': os.path.basename(a.out), 'sha256': hashlib.sha256(out).hexdigest()},
          'cave': {'body': f'0x{CAVE:08X}', 'va': f'0x{va:08X}', 'used': need,
                   'state': f'0x{ST:08X}', 'path': f'0x{PATH_VA:08X}',
                   'code': f'0x{CODE_VA:08X}'},
          'cave2': {'body': f'0x{CAVE2:08X}', 'va': f'0x{worker_va:08X}', 'used': len(w)},
          'sites': [{'offset': f'0x{SITE_N:08X}', 'label': 'capture_normal -> hook'},
                    {'offset': f'0x{SITE_WORKER:08X}', 'label': 'worker_resource -> worker'}],
          'notes': ['只挂 normal，fast/连拍保持原生（无声）',
                    'PCM 从卡 C:\\SHUTTER.WAV 读，34816 B',
                    '无菜单、无音量调节（音量固定 d1=100）',
                    '未真机验证：不得据此声称能出声']}
    open(os.path.splitext(a.out)[0] + '.patch.json', 'w', encoding='utf-8').write(
        json.dumps(pj, ensure_ascii=False, indent=1))
    print(f'out  : {a.out}\nsha  : {hashlib.sha256(out).hexdigest()}')


if __name__ == '__main__':
    main()
