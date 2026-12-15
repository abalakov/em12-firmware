# EM12 Firmware（Olympus OM-D E-M1 II / E125）

E-M1 II（机型码 E125，原厂 v3.7.0）固件修改与逆向工作区。固件二进制在 [GitHub Releases](https://github.com/jinl1874/em12-firmware/releases) 下载（本仓库不跟踪打包的 BIN）。

## 1.5.1 Alpha 色轮移植版本（基于 v1.4.8 XPAN8 开发）

本分支在 1.5.0 Alpha 的色轮和 XPAN 基础上，新增普通录像固定时长限制解除、半按保留侧边参数、录像细红框及实验性鱼眼补偿菜单解锁。已初步实测，暂未发现重大问题。

**鱼眼补偿**　已测自动对焦镜头未见明显矫正，手动鱼眼镜头尚未测试，不保证有效。刷写前请阅读已知限制和免责声明。

[下载 1.5.1 Alpha](https://github.com/jinl1874/em12-firmware/releases/tag/v1.5.1-alpha) · [用法、免责声明与构建](docs/E125_v1.5.1-alpha_ColorWheel_README.md) · [补丁清单](patches/E125_v1.5.1-alpha_ColorWheel.patch.json)

## 最新版本：v1.4.8 — XPAN 65:24（Latest · 真机全验）

| 项目 | 值 |
|---|---|
| 固件文件 | `E125_v1.4.8_XPAN8.BIN`（93,050,944 B，见 Release **v1.4.8**） |
| SHA-256 | `7758308a3629647518b6ac3beb9edcde1ea25e46970b5a60da6116ed85d7a352` |
| 基底血统 | v1.4.0-Stable（机内 LUT + ISO 25600 + 六款胶片 LOOK + HUD 短名） |
| 状态 | **真机全验**：出图 / 回放 / 移对焦点 / AF 图形 / 取景框 + 显示层全 65:24 + 全 6 种网格铺满整屏 |

### 新功能：XPAN 65:24 宽画幅

**XPAN = 65:24（约 2.71:1）宽画幅**——把隐藏画幅位改造成中画幅式宽屏，取景、拍摄、回看、回放整条链路一次打通。

- **入口**：`MENU → 拍摄菜单 1 → 照片比例设定 → 65:24`（原 `3:4` 档）
- **出图**：**5184 × 1920**（RAW 5184 × 3888，可后期裁切）；M/S/50M/25M = **1824×676 / 720×266 / 4592×1701 / 3248×1203**
- **取景**：640 × 240 横向宽条取景框；移对焦点不黑屏，AF 圆圈 / 四角 / 全区 / 测光标齐全
- **回放**：即时回看与已存照片均不拉伸（内嵌预览 1024 × 384）
- **显示层**：菜单比例名、尺寸六行、SCP / OK 页画幅格、LV 比例条 5 芯片、图中尺寸文字全部显示 `65:24` / `5184x1920`
- **构图网格**：6 种类型全部铺满整屏——横线到屏幕两边、竖线贯穿上下，与 4:3 观感一致
- 4:3 / 3:2 / 16:9 / 1:1 完全不变；**代价**：原 2912 × 3888 竖幅 3:4 被占用（约 1100 万像素）

### 真机验证

| 项 | 结果 |
|---|---|
| 出图 5184×1920 / 回放不拉伸 / 移对焦点不黑屏 / AF 全有 / 取景框宽条 | ✅ |
| 菜单比例名 `65:24` / 尺寸六行 | ✅ |
| SCP / OK 页画幅格 · LV 比例条 5 芯片 · 图中尺寸文字 | ✅ |
| 构图网格（全部 6 种类型，铺满整屏） | ✅ |

模拟器成品回归：启动无 fault，网格几何与定版件逐点一致，右侧画幅标签显示 `65:24`。

文档：[`docs/E125_v1.4.8_XPAN8_README.md`](docs/E125_v1.4.8_XPAN8_README.md) ·
补丁：[`patches/E125_v1.4.8_XPAN8.patch.json`](patches/E125_v1.4.8_XPAN8.patch.json)

> 回滚：`v1.4.0-Stable` Release（XPAN 之前的正式稳定版）。内部版本字段未改，设置菜单仍显示 3.7.0 属正常。

## 功能总览（v1.4.8 包含）

| 功能 | 说明 |
|---|---|
| **XPAN 65:24** | 本版新增，见上；5184×1920 宽画幅，整条拍摄链路 + 显示层 + 网格全部到位 |
| **机内 Quasi LUT**（8 槽） | SD 卡根 `QLU40.BIN`/`QLU41.BIN` 曲线库，按 Q 键切槽；HUD 短名 `1:LEM`…`8:HAS` 随槽切换，真机已验 |
| **HUD 修复** | 标签框 48 → 112 px、字体 fid 25 → 17，8 槽唯一 tag（移植自 E-M1 III） |
| **ISO 上限 25600** | 9 处补丁，继承自 v1.3.0-C，真机验证通过 |
| **六款胶片 LOOK** | 画面模式 Custom 下：Astia / Portra 400 / Classic Neg / Eterna / Polaroid / Cross Proc.（Stage13 移植） |
| **视频限时解除 · 景深合成白名单** | 继承 v1.0.15 / v1.1.01 血统 |
| **简体中文标题** | 自定义 LUT 菜单项中文标题（block1 `sid 0x678`） |

> QLU40 / QLU41 曲线库在 **v1.4.0-Stable** Release 附件中；只刷 v1.4.8 固件不影响已有卡根目录的曲线库。

## 稳定基线：v1.4.0-Stable — HUD / LUT / ISO / LOOK 正式版

| 项目 | 值 |
|---|---|
| 固件文件 | `E125_v1.4.0-Stable_A_FID17.bin`（93,050,944 B，见 Release **v1.4.0-Stable**） |
| SHA-256 | `8ba73b698e3a1a913120c3c4d88a43d5176b527d48bd48fa7bef256dd3f60325` |
| 基底 | `E125_v1.3.0_C_IDFIX.BIN`（SHA `6895f09b868dea2d179fd8e635385a3f55e5703d18cc740f14baf5e5b422374f`，真机已验 LUT） |
| 状态 | Q 键 LUT 切换 / HUD 短名 / 色彩输出三项真机已验 |

将上游 E-M1 III `apply_lut_ux_enhancements` 的 HUD 修复移植到 E125：标签框 **48 → 112 px**、字体 **fid 25 → 17**，HUD 短名用固件内置的 8 槽唯一 tag（`1:LEM` … `8:HAS`）。上游主分支实时读 SD 卡名字，E-M1 II 的 loader 内存布局不同，本版走上游 fallback 的静态名表（详见报告 §4）。

补丁清单：[`patches/E125_v1.4.0_HUD.patch.json`](patches/E125_v1.4.0_HUD.patch.json)
完整报告：[`docs/E125_v1.4.0_HUD移植_交付报告.md`](docs/E125_v1.4.0_HUD移植_交付报告.md)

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

- **v1.4.8（Latest）**：`E125_v1.4.8_XPAN8.BIN`（XPAN 65:24 定版：宽画幅 + 显示层全 65:24 + 全 6 种网格铺满整屏），见 Release **v1.4.8**。
- **v1.4.0-Stable**：`E125_v1.4.0-Stable_A_FID17.bin`（HUD + 机内 LUT + ISO 25600 + 六款 LOOK）；同 Release 附 `QLU40.BIN`/`QLU41.BIN` 曲线库与 `E125_v1.3.0_C_IDFIX.BIN` 基底 / 回退固件。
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
patches/    各版本补丁清单（base64 / hex 偏移格式，含 v1.4.0 HUD / v1.4.8 XPAN）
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
| v1.4.8 | **Latest**：XPAN 65:24 定版——宽画幅整链路 + 显示层全 65:24 + 全 6 种网格铺满整屏；`7758308a…` |
| v1.4.0 | v1.3.0-C 基底 + E-M1 III HUD 修复（112 px 标签框、fid=17、内置 8 槽名表）；正式版号 v1.4.0-Stable |
| v1.1.01 | **新线**：v1.0.06 基底（自动 ISO 25600）+ 六款胶片 LOOK，排除光圈 / 焦点包围 / 视频限时 / 景深白名单 |
| v1.0.15 | Stage13 胶片 LOOK（v1.1.01 的 LOOK 组件来源，真机通过） |
| v1.0.14 | 自研 LUT CURVE8（真机曾死机，原因：原厂 CALL mask=0xf0 不保护 A1） |
| v1.0.16 | v1.0.14 的 A1 修复版，未真机验证；与 Stage13 线无关 |
| v1.0.12 | 自研 LUT CURVE，代码洞越界导致真机死机 |
| v1.0.06 | NO_IR_NO_UI，曾真机通过（v1.1.01 的基底） |

## 免责声明

固件修改有变砖风险。刷机前请准备原厂恢复固件并确保电量充足。本项目与 Olympus/OM System 无关联。
