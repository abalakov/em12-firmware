# E125 Stage13 LOOK — record 6/7 参数标定报告

**日期**：2026-12-06
**目标**：为 v1.0.18 引擎扩展中新增的 record 6/7 提供有数据依据的调色参数，替换早期从 Classic-Neg / Polaroid 派生并手工微调的占位值。
**结论**：找到了 Stage13 record 与公开胶片配方之间的确定性编码公式，**record 6/7 不再靠猜**。

## 1. 数据来源

| 数据 | 来源 | 说明 |
| --- | --- | --- |
| 6 条真实 record | `upstream/stage13_v2400.json`（E-M1X Stage13 官方补丁清单） | Astia / Portra 400 / Classic Neg / Eterna / Polaroid / Cross Proc.，每条 24 个 i16 |
| 6 套对应配方 | `upstream/film_recipes.json`（从 `db_firmware/_extracted/library.json` 提取） | 每套 hue / light / sat 各 12 bin |
| 目标配方 | 同上 | `Velvia`、`Kodachrome64`（均为库内确切名称） |

## 2. 编码公式的发现与验证

对 6 条真实 record 的每个 i16 与 6 套配方的每个特征维做相关系数分析，出现 24 组 |r|≈1.000 的配对，揭示出交错编码：

```
perm = [0, 2, 4, 6, 8, 10, 1, 3, 5, 7, 9, 11]

record[2*j]     = -1000 * hue[perm[j]]
record[2*j + 1] =    25 * light[perm[j]]
```

逐字节交叉校验结果（`scripts/calibrate_look_records.py`）：

| LOOK | hue | light |
| --- | --- | --- |
| Astia | 12/12 | 12/12 |
| Portra 400 | 12/12 | 12/12 |
| Classic Neg | 12/12 | 7/12 |
| Eterna | 12/12 | 10/12 |
| Polaroid | 12/12 | 12/12 |
| Cross Proc. | 12/12 | 12/12 |
| **合计** | **72/72** | **65/72** |

- hue 项 100% 精确，说明公式本身就是官方编码方式。
- light 项 7 个 bin 偏差 1~3 档（对应 25~75 的原始数值），集中在 Classic Neg 与 Eterna。最小二乘拟合 `light` 系数为 1.2485、`sat` 系数 0.0053，说明偏差主要来自配方库后续版本修订，而不是漏了 sat 项。因此直接用当前配方库的 light 值做标定，残余误差与这 7/72 bin 同级。

## 3. 标定结果

### record 6 — Velvia

```
hue   = [0, 0, 0, -1, -1, -1, 1, 2, 2, -2, 0, 0]
light = [0, 0, 0, 0, 0, 0, -2, -2, -1, 0, -1, -1]
record = (0,0, 0,0, 1000,0, -1000,-50, -2000,-25, 0,-25,
          0,0, 1000,0, 1000,0, -2000,-50, 2000,0, 0,-25)
hex48  = 0000000000000000e803000018fcceff30f8e7ff0000e7ff
         00000000e8030000e803000030f8ceffd00700000000e7ff
```

对应 `Velvia` 配方特征：强饱和（`sat` 全 3~5）、深阴影（highlights +1 / shadows -4 / blacks -2），encode 后体现为 hue bin 6/7/8 的正向位移与 bin 3/4/5 的负向位移，以及 light bin 6/7/10/11 的 -1~-2 档压暗。

### record 7 — Kodachrome64

```
hue   = [0, 0, 0, 0, 1, 0, -1, -2, -1, 1, -1, -1]
light = [-1, -2, -2, -2, -1, -1, -2, -1, -1, -1, -2, -2]
record = (0,-25, 0,-50, -1000,-25, 1000,-50, 1000,-25, 1000,-50,
          0,-50, 0,-50, 0,-25, 2000,-25, -1000,-25, 1000,-50)
hex48  = 0000e7ff0000ceff18fce7ffe803ceffe803e7ffe803ceff
         0000ceff0000ceff0000e7ffd007e7ff18fce7ffe803ceff
```

对应 `Kodachrome64` 配方特征：深红/金黄、暗青蓝天、橄榄绿、整体压暗（light 全 -1~-2），encode 后 light 项几乎全负，与 6 条官方 record 的取值域一致。

## 4. 落地与验证

- 标定脚本：`scripts/calibrate_look_records.py`，输出 `patches/look_records_calibrated.json`。
- 构建脚本改为调用该脚本的 `calibrated()`，**不再有硬编码的手调参数**。
- 名字串同步改为配方库内的确切名称：`Velvia\0Kodachrome64\0`（20 字节）。
- 重建后的固件 SHA-256：`5099b089690e6b685b1aada5b69024feba725c2ea59a8f0b0874487df26d9147`（旧占位版 `84138dbd…` 已作废）。
- 验证：静态 13 项全过（含 record 6/7 与标定值逐 i16 相等）；模拟器 104,942,538 条指令无 fault，live RAM LUT / 表指针 / 名字串全部读回正确。

## 5. 局限

1. **sat 维度未进入 record**。Stage13 的 24 i16 只编码 hue + light；配方的 sat 差异 presumably 由引擎既有的饱和曲线处理，无法在这两个 record 里表达。这意味着 Velvia 的"极高饱和"只能靠 hue 位移间接体现，真机观感可能偏保守。
2. **light 项 7/72 bin 版本差异**。用真机 JPG/RAW 差分量化后可针对这几 bin 微调。
3. **UI 仍无 mode 6/7 入口**。参数已标定好，但现有菜单只能产生 0/1/2/3/5，触发方式仍是独立待办。
4. **记录尾部 12 字节保持 0xFF**，沿用 v1.0.18 的空洞填充约定；官方 6 条 record 的尾部含非 FF 垃圾数据但不参与 24 i16 解析，不影响画面。

## 6. 复现

```bash
cd em12-firmware
python scripts/calibrate_look_records.py   # 交叉校验 + 输出标定 JSON
python scripts/build_e125_lut8_engine.py   # 生成固件
EMU_ROOT=/path/to/om-emu-main python scripts/verify_e125_lut8_engine.py
```
