# E125（E-M1 II）移植 open-em1m3 三项功能：分析与第一阶段实现

日期：2026-12-06　基线：`E125_v1.0.15_STAGE13_LOOK.BIN`（真机已验收通过）

## 1. 下载与本地化

| 项目 | 本地路径 | 提交/版本 |
|---|---|---|
| 用户截图所指仓库 | `F:/User/OM-EM12/open-em1m3/` | `77924dc` (2026-12-05) |
| 上游 XPAN 来源 | `F:/User/OM-EM12/_upstream_E-M1-Miii/` | `cc06ab9` (2026-12-04) |
| Quasi-LUT 资产 | `db_firmware/_extracted/assets/quasi-lut-em1iii.json`（此前已有） | db v0.4.7 |

`open-em1m3` 仓库**只含构建脚本、工具源码和文档**，不含原厂固件，也不含上游依赖的
`E-M1-Miii/tools/*`、`quasi_lut/quasi_bank_v4/quasi_fit` 模块；真正的补丁表在上游仓库和
db.firmware 0.4.7 的 Release 资产中。本次已把两处依赖全部下载落盘。

## 2. 三项功能的实现机制（E139 侧）

### 2.1 XPAN 65:24
来源是 `E-M1-Miii/builder/mods.json` 的 `panorama` 项，**151 处写入**，分 9 个阶段：
1. 改写画幅 validator 允许值，加入隐藏 id 6（原厂 7:6）；
2. 改菜单/SCP/Live Control 选项表与标签（17:9 槽位改成 `Panorama`，字符串 0x00F1）；
3. 改 id 6 的拍摄几何：W/H 尺寸表、ORF AspectFrame 跳转、LV/AF 比例对；
4. 改 49 张按画幅寻址的 (w,h) 表、8 个取景/回放方框开关、AF 目标表；
5. 改 SCP 像素数 readout、19 处 AF 目标位置表；
6~9. 改 AF 游标范围、AF 执行器、控件、录像信息观察器共约 130 处按需把 6 映射回 3（16:9），
以避开 AF/测光取 16:9 的分支。

E139 的 GUI blob 是 `olycompress`，菜单改动先在解压后的 Blob B 上做再重新压缩，且要同步修改
loader bank1 上界（C1 冲突）。E125 **没有** `olycompress`，GUI 表直接位于 block0 明文，这部分反而简单。

### 2.2 8 款实时胶片 LUT
`build_custom_e139.py::build_curated_film_cfg` 生成 8 个配方（Classic Chrome / Classic Neg /
Ricoh GR-Neg / Ricoh GR-Pos / Portra 400 / Gold 200 / Kodachrome 64 / CineStill 800T），
经 `quasi_lut.normalise` 归一化后由 `quasi_bank_v4.encode` 打包为 41,808 B 的 QSB4 银行文件。
机内侧是 `quasi-lut-em1iii.json` 描述的 Quasi LUT 引擎：3 处色彩 hook、10 余段代码洞、独立
菜单 20 处、SD 加载器 27 处、UI 12 处、菜单块 7,520 B。

### 2.3 QLU40.BIN 与桌面编辑器
`tools/e139_lut_tool.py`：导入 `.cube/.xmp/.lrtemplate`（最多 8 槽）→ `quasi_fit.fit` 拟合
12 色相 HSL + 影调曲线 → `quasi_bank_v4.encode(cfg, 1)` → 输出 `QLU40.BIN`/`QLU41.BIN`
（41,808 B，CRC32）。固件侧 SD 加载器从卡根读取该文件；HUD 还直接从 `QLU40.BIN` chunk2
偏移 `0x28A0 + slot*20` 读槽位名。编辑器与文件格式完全依赖 E139 的 Quasi LUT 引擎。

## 3. E125 可移植性判定（逐项）

| 功能 | 判定 | 依据 |
|---|---|---|
| XPAN 65:24 **几何/菜单** | ✅ 可移植（本次已做） | E125 保留与 E139 同构的隐藏 7:6 数据：22 字节比例表 body `0x24D504`（VA `0x6026E524`，与 E139 `0x6025AB38` 内容逐字节相同）；15 张 9 行 `(w,h)` 表；2 张尾项 `17:9` 的标签表（VA `0x6124E3E4`/`0x612AB7F4`）；21 张图标选项表。E125 字符串资源中已有 `Panorama` 与 id `0x00F1`。 |
| XPAN **完整 AF/LV/回放行为** | ⚠ 未移植 | E139 的约 130 个 AF/测光/SCP 映射点没有 E125 对应地址；直接搬 E139 偏移会改到无关代码。需要按 E125 符号/调试表逐点重定位，属于多轮真机迭代，不是小补丁。 |
| 8 款 LUT（E139 Quasi LUT 引擎） | ❌ 不能整套移植 | E125 无 QSB4/QSL1/QST2/QST5 标记（全盘扫描 0 命中），无 Quasi LUT 菜单/SD 加载器；E139 的 SD loader 是 4KB MN10300 汇编 + Block2 initramfs 替换，含大量 E139 绝对地址（`0x61xxxxxx`），无法重定位到 E125。 |
| 8 款 LUT（沿用 v1.0.15 Stage13 机制） | ⚠ 部分可行 | Stage13 blob 已把记录数钳到 `<8`、LUT 有 8 项，但 E125 只有 6 个可编辑 picture-mode 槽位（4 张表各 6 项 kind=1/id=0x001B），其余表项是曝光值/其他设置；扩到 8 需要新增两个可编辑槽位并重排属性 0xD3 的取值映射。 |
| QLU40.BIN 热加载 + `.cube` 导入 | ❌ 当前不可行 | 文件格式可由桌面工具生成，但 E125 固件侧没有读取该文件的加载器；实现一个等于重写 Quasi LUT 引擎（色彩 hook + SD 文件 I/O + HUD + 菜单 + 状态机）。 |
| 真机验证条件 | — | E125 无 ISP 仿真，颜色与取景框只能在真机目视；v1.0.17 仅做了结构/模拟器验证。 |

## 4. 本次落地：v1.0.17 XPAN 65:24 几何版

产物：`BIN_EDITED/E125_v1.0.17_XPAN65_24_GEOM.BIN`
SHA-256 `dd9d1a51d77ea4c4e5fc415ed2007c55b5ef7c4a67155233b66a735ef019cfc0`
（基于 v1.0.15，38 处补丁 / 326 字节；内部版本字段仍为 0x3700，block0 校验和 = 0）

修改内容：
1. 比例表 id 6：`07 06`（7:6）→ `41 18`（65:24）；
2. 15 张尺寸表 row 6：宽度取 4:3 与 16:9 行宽度较大者，高度按 `round16(w*24/65)`，
   例如 `8160x6120 → 8160x3008`、`5760x4320 → 5760x2128`、`1280x960 → 1280x480`；
3. 2 张菜单标签表末项：`17:9 (0x0CBD)` → `Panorama (0x00F1)`，值 10 → 6；
4. 21 张图标选项表末项：值 10 → 6（17:9 在静态拍摄中原本就不提供）。

真机 section 闸门：26 处写入落在已加载 section 内，12 处为对原有 XIP 字节的原地改写
（不新增数据），无重叠。构建脚本 `learning/build_e125_xpan_phase1.py`。

模拟器验证 `learning/verify_e125_xpan_phase1.py`：state=running，104,942,538 指令无 fault；
回读比例表 `4118`、尺寸表 `e01fc00b / 80165008`、两张标签表 `060000000400f100…`、
Stage13 调用点与计数字节均正确。**这不等于真机可用**：AF 框、测光点、网格和回放方框仍按
16:9/7:6 原始分支工作，需真机逐项确认。

## 5. 风险与使用建议

- **不要刷到唯一在用的机身**。G 盘卡目前仍是 v1.0.15（真机已通过），不要覆盖。
- 若要测试 v1.0.17：用备用机或确认可随时刷回 `E1259999_FACTORY_RESTORE.BIN`（原厂 691a8a8e）。
- 测试顺序：先看菜单是否出现 Panorama → 选 65:24 拍一张 JPG+ORF → 检查是否 5184x1920 类宽幅、
  是否有拉伸/黑边 → 检查 AF 框与回放显示。任何异常立即刷回。
- `.cube`/QLU40.BIN 相关功能本次**没有**加入固件；桌面工具源码已下载，可在
  `open-em1m3/tools/e139_lut_tool.py` 查看，但其输出当前只适用于 E139。

## 6. 若要继续推进，建议顺序

1. **真机验证 v1.0.17 的 65:24 成像与取景框**，记录哪些 AF/LV 分支出错；
2. 用 om-emu 的 `iseq`/调试表定位 E125 中读取画幅 id 的函数，按 E139 stage 4~9 的作用
   逐点建立 E125 地址映射（预计仍需 100+ 处补丁）；
3. LUT 方面先在 v1.0.15 的 Stage13 blob 上扩到 8 条记录（blob 可从 0x240 扩到 0x2C0，
   sec6 空余 0x740 B），并解决两个新增 picture-mode 槽位与属性 0xD3 映射；
4. 最后才考虑把 QSB4 银行格式与 SD 加载器移植到 E125 —— 这是独立子项目，
   不建议与 XPAN 合并开发。
