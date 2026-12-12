# EM12 Firmware（Olympus OM-D E-M1 II / E125）

E-M1 II（机型码 E125，原厂 v3.7.0）固件修改与逆向工作区。

## 当前版本：v1.4.0 — 移植 E-M1 III 的 HUD 修复（方案 A）

| 项目 | 值 |
|---|---|
| 固件文件 | `E125_v1.4.0_HUD.BIN`（93,050,944 B，见 GitHub Release **v1.4.0** 附件） |
| SHA-256 | `8ba73b698e3a1a913120c3c4d88a43d5176b527d48bd48fa7bef256dd3f60325` |
| 基底 | `E125_v1.3.0_C_IDFIX.BIN`（SHA `6895f09b868dea2d179fd8e635385a3f55e5703d18cc740f14baf5e5b422374f`，真机已验证 LUT） |
| 改动量 | block0 明文 204 B / 8 处写入区，其余 4 个块逐字节不动 |
| 状态 | 静态语义 59/59、运行时 DRAM 探针 16/16、13 帧导航回归 14/14 一致；fid=17 字模仍待真机目视 |
| 保底版 | `E125_v1.4.0_HUD_FID25.BIN`（fid=25 + 去冒号标签），对应补丁清单见交付报告 §7 |

将上游 E-M1 III `apply_lut_ux_enhancements` 的 HUD 修复移植到 E125：标签框 **48 → 112 px**、
字体 **fid 25 → 17**，HUD 短名改为固件内置的 8 槽唯一 tag（`1:LEM` … `8:HAS`）。
上游主分支实时读 SD 卡名字，E-M1 II 的 loader 内存布局不同，本版走上游 fallback 的静态名表（详见报告 §4）。

补丁清单：[`patches/E125_v1.4.0_HUD.patch.json`](patches/E125_v1.4.0_HUD.patch.json)
完整报告：[`docs/E125_v1.4.0_HUD移植_交付报告.md`](docs/E125_v1.4.0_HUD移植_交付报告.md)

## v1.4.6 XPAN — 65:24 画幅（五层全通，含回放）

| 项目 | 值 |
|---|---|
| 固件文件 | `firmware/E125_v1.4.6_XPAN.BIN`（93,050,944 B） |
| SHA-256 | `19389961e4a8aadd8e14f274526ab9bbea8d35ca1453d8a4145e9c444046edfb` |
| 基底 | `E125_v1.4.5_XPAN.BIN`（`c2bb3e09…`）→ 再上溯 `v1.4.0_HUD` |
| 相对 v1.4.5 | **4 字节**（相对 v1.4.0_HUD 189 字节） |
| 状态 | **真机五层全验**：出图 5184×1920 / LV 取景框 65:24 / 即时回看 / 菜单可选 / **已存照片回放不拉伸** |

把 E125 的隐藏画幅 id 6（原厂 7:6）改造成 **65:24（XPAN）**：

- **几何层**：采集窗口 idx6 `0x6050AD0C` + 输出表 row6 档0 W `0x60556DAA` / H `0x60556F48` → 5184×1920
- **选择层**：validator 值列表 `[1,3,2,4,9]` → `[1,3,2,4,9,6]`（cave `0x12C5E80`）+ stills 规则 map 加 `{6,6}`（cave `0x12C5E90`）
- **取景框层**：8 组 jt[0] 指向 cave `0x12C5F00` 的 stub，各写 640×240
- **回放层（v1.4.6 新增）**：输出表 **asp6 档6** `0x60556DB6` 896→1024、`0x60556F54` 768→384

### 回放问题根因

相机往 JPEG 里嵌三张图，**回放显示的是第三张**。它的尺寸直接取「输出尺寸表」该画幅的**第 6 档**。
原厂码 6 的档 6 = 896×768（7:6），而 65:24 主图是 5184×1920（2.708）——
主图被非等比拉进 896×768 → 横向压扁 **2.31 倍** → 回放看到的就是这张畸变图。

改成 1024×384 后横纵缩放 0.1975 / 0.2000（差 1.25%，肉眼不可辨），实测样本 `PC120792.JPG`。
**此前 T28–T41 共 16 次实验全无效**：改的都是不参与预览生成的表；T26 修主图只动档 0，档 6 从未被碰过。

报告：[`docs/E125_v1.4.6_XPAN_回放机理报告.md`](docs/E125_v1.4.6_XPAN_回放机理报告.md)（§1–§28）
复盘：[`docs/E125_v1.4.5_XPAN_复盘.md`](docs/E125_v1.4.5_XPAN_复盘.md)
补丁：[`patches/E125_v1.4.6_XPAN.patch.json`](patches/E125_v1.4.6_XPAN.patch.json)
画幅表扫描工具：[`scripts/scan_aspect_tables.py`](scripts/scan_aspect_tables.py)

> 回滚点：`firmware/E125_v1.4.5_XPAN.BIN`（回放仍拉伸，其余功能相同）。
> ⚠️ 判定件 T34–T41 全部为实验件，**不要刷**（T38 会直接废掉画幅选择）。

## 并行线：v1.1.01 — v1.0.06 基底 + 六款胶片 LOOK（合成版）

| 项目 | 值 |
|---|---|
| 固件文件 | `E125_v1.1.01_LOOK_ONLY.BIN`（93,050,944 B） |
| SHA-256 | `739d430e6655f445549396c84c99c30b6c1b71bc638622f9f14af5414ae6f2cd` |
| 内部版本字段 | `0x3700`（未改，设置菜单仍显示 3.7.0） |
| 补丁规模 | 36 处 / 933 字节 |
| 状态 | 模拟器 PASS（1.07 亿指令 0 fault）+ 菜单取证，待真机拍验收 |

**成分**：从 v1.0.06（`NO_IR_NO_UI`，相机最后一次硬件完全正常的版本）打基底，
**去掉光圈调节与焦点包围**，**只加六款胶片 LOOK**，别的一概不加。

- ✅ 自动 ISO 上限 25600（9 处，继承自 v1.0.06，真机已验证）
- ✅ 六款胶片 LOOK 核心（27 处，继承自 v1.0.15 Stage13 移植）
- ❌ 光圈环 / 光圈调节、焦点包围（焦点堆栈）、视频限时解除、景深合成白名单 —— 全部排除

报告：[`docs/E125_v1.1.01_LOOK_ONLY_合成版报告.md`](docs/E125_v1.1.01_LOOK_ONLY_合成版报告.md)

## 上一稳定版：v1.0.15 — Stage13 胶片 LOOK（已真机验收）

> 实验分支 **v1.0.29**（八槽机内 LUT，模拟器 PASS、未真机验证）见 [`docs/E125_v1.0.29_八槽LUT菜单报告.md`](docs/E125_v1.0.29_八槽LUT菜单报告.md)。它把八个 LUT 接进原厂画面模式菜单，不刷主用机身。


从 `bk2gf59w5d-ui/em1x-mod` Release v2.1.0（E-M1X 专用 Builder）逆向并等价移植到 E125。

| 项目 | 值 |
|---|---|
| 固件文件 | `E125_v1.0.15_STAGE13_LOOK.BIN`（93,050,944 B） |
| SHA-256 | `02ca95d8b6b9c694c2ed126a6b78a5d10bd7fbcf75d8ff581162580dd660a499` |
| 内部版本字段 | `0x3700`（未改，设置菜单仍显示 3.7.0） |
| 补丁规模 | 30 处 / 882 字节 |
| 状态 | 真机刷入成功、菜单可见、成像参数确认生效 |

功能：六套画面模式改名并换参数（Astia / Portra 400 / Classic Neg / Eterna / Polaroid / Cross Proc.）、解除视频限时、景深合成白名单。

> 注意：这是 Olympus 既有画面模式参数的替换，**不是** Fujifilm 式完整胶片模拟（无色彩矩阵、曲线、颗粒、halation）。详见 `docs/E125_v1.0.15_Stage13_真机验收报告.md` 第 6 节。

## 下载

固件二进制放在 GitHub Releases 附件中（本仓库不跟踪打包的 BIN）：

- **v1.4.0**：`E125_v1.4.0_HUD.BIN`（推荐 A 版），见 Release **v1.4.0**。
- **v1.0.15**：`E125_v1.0.15_STAGE13_LOOK.BIN`，原厂恢复固件 `E125_v3.7.0_FACTORY.BIN` 同在该 Release。

**v1.1.01 暂未发布 Release**，按下方「从源码重建」在本地复现即可，产物 SHA 为 `739d430e…`。

**解包后的明文 body 随仓库分发**：`extracted/E125_v3.7.0_body.bin`（23 MB，原厂 block 0 去混淆后的代码/数据基准）。这是所有补丁和逆向的地址基准，可直接用于反汇编和查表。来源、SHA、重新生成方法见 [`docs/E125_固件解包说明.md`](docs/E125_固件解包说明.md)。

## 刷机

1. SD 卡格式化为 FAT32（≤32 GB），根目录建 `DCOLYMP` 文件夹；
2. 固件改名为 `E1259999.BIN` 放入 `DCOLYMP/`；
3. 相机 OFF → **按住 OK 不放** → 拨到 ON；
4. 橙色灯常亮约 10~20 秒为刷写中，**期间绝对不要断电或拔卡**；
5. 完成后取卡、正常开机。

完整说明见 `docs/刷机说明.txt`。

## 六套 LOOK 在哪看

```
MENU → [拍摄菜单 1] → [画面模式 / Picture Mode]
     → 光标移到 [Custom / 自定义] → 按右方向键进入
     → Picture Mode 行再按右键 → 展开六个 LOOK 名称
```

进去后能看到六个新名字。**必须退回顶层把当前画面模式选中为 `Custom`，成像才会套用参数**；只在子菜单看名字不会改变拍摄结果。

## 目录结构

```
firmware/   打包固件与原厂恢复固件（不进 git，见 Release 附件）
extracted/  原厂解包明文 body（23MB，逆向地址基准）
patches/    各版本补丁清单（base64 / hex 偏移格式，含 v1.4.0 HUD）
scripts/    构建、验证、逆向分析脚本（已改为仓库相对路径）
upstream/   官方 E-M1X Stage13 补丁 manifest（逆向输入）
docs/       移植报告、真机验收报告、刷机说明、解包说明
assets/     真机照片对比图
```

## 从源码重建

需要 Python 3；`firmware/E125_v3.7.0_FACTORY.BIN` 必须存在（从 Release 附件下载后放到该路径）。

```bash
python scripts/build_e125_stage13.py     # v1.0.15
python scripts/build_e125_v1101.py       # v1.1.01（v1.0.06 基底 + LOOK）
```

脚本会：
1. 用 `apply_lut_v4.load_ranges()` 做真机 section 闸门（E125 是 flash-copy family，越界写入 = 真机未初始化 RAM）；
2. 校验 E125 全部锚点；
3. 从官方 manifest 重建 0x240 B blob 并重定位 5 个地址；
4. 打 30 处补丁、重算块校验；
5. 输出固件到 `firmware/`，补丁清单到 `patches/`。

重建产物 SHA 必须与上表一致。**可选**：把 E-M1X v2.4.0 原厂固件放到 `firmware/EM1X_v2.4.0_STOCK.BIN`，可启用计数字节的自动发现与 property reader 逐字节对比；缺失时用已验证常量 `0x4BC710`。

其他脚本：

```bash
python scripts/verify_e125_stage13.py --fw firmware/E125_v1.0.15_STAGE13_LOOK.BIN --port 18915
python scripts/verify_e125_v1101.py --port 18911
python scripts/stage13_coverage.py
python scripts/look_tables_audit.py
node scripts/disfull.mjs <binary> <start> <count>   # MN10300 反汇编
```

注意：模拟器没有 ISP，`verify_e125_stage13.py` 只能验证补丁落地与代码不 fault，**不能验证色彩效果**；色彩只能在真机目视。

## 版本历史（旧版二进制未随仓库分发）

| 版本 | 说明 |
|---|---|
| v1.4.0 | v1.3.0-C 基底 + E-M1 III HUD 修复（112 px 标签框、fid=17、内置 8 槽名表），A 版已发布 Release，待真机目视字模 |
| v1.1.01 | **新线**：v1.0.06 基底（自动 ISO 25600）+ 六款胶片 LOOK，排除光圈/焦点包围/视频限时/景深白名单 |
| v1.0.15 | Stage13 胶片 LOOK（v1.1.01 的 LOOK 组件来源，真机通过） |
| v1.0.14 | 自研 LUT CURVE8（真机曾死机，原因：原厂 CALL mask=0xf0 不保护 A1） |
| v1.0.16 | v1.0.14 的 A1 修复版，未真机验证；与 Stage13 线无关 |
| v1.0.12 | 自研 LUT CURVE，代码洞越界导致真机死机 |
| v1.0.06 | NO_IR_NO_UI，曾真机通过（v1.1.01 的基底） |

## 免责声明

固件修改有变砖风险。刷机前请准备原厂恢复固件并确保电量充足。本项目与 Olympus/OM System 无关联。
