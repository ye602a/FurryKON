> [!WARNING]
> **当前分支 `exp/furrykon-744-zerohook-preview`**：包含面向全系 EXPEED 7 纯权重加载器（`z52-fxcore` / `z8-extended` / `zf-mods` / `z502`）的 **零固件钩子 `FurryKON-744 v2`（Birds 槽位）实验预览权重与本地一键合成器**。仅通过 EXPEED 7 OpenCL 硬件位精确离线仿真，尚未上实体相机实拍——详情与一键命令请先阅读 **[README_744_PREVIEW.md](README_744_PREVIEW.md)**。

<p align="center">
  <img src="docs/assets/furrykon_hero_banner.png" alt="FurryKON — EXPEED 7 In-Camera Fursuit Subject & Eye-AF" width="100%" />
</p>

<p align="center">
  <a href="#zh"><strong>简体中文</strong></a> ·
  <a href="#en"><strong>English</strong></a> ·
  <a href="https://github.com/ye602a/OpenFurryAF-Data"><strong>🤝 共建素材 (OpenFurryAF-Data)</strong></a> ·
  <a href="https://github.com/ye602a/Konestra-Z5II"><strong>🪟 Z5II 通用底座 (Konestra-Z5II)</strong></a> ·
  <a href="#dual-expeed6"><strong>🧪 Dual EXPEED 6 (Experimental)</strong></a> ·
  <a href="AGENT_MERGE_GUIDE.md"><strong>🤖 AI Agent Auto-Merge Guide</strong></a> ·
  <a href="docs/03_z5ii_backup_build_flash_guide.md"><strong>🛡️ Safety & Flash Guide</strong></a> ·
  <a href="ROADMAP.md"><strong>🗺️ Roadmap</strong></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Model-V4.1_WiSE--FT_a55_(Default)-E04426?style=flat-square&labelColor=17171A" alt="V4.1 WiSE-FT a55 Default" />
  <img src="https://img.shields.io/badge/Nikon_Z5II-C_1.20_%2B_SD_Hot--Load_Verified-245943?style=flat-square&labelColor=17171A" alt="Z5II C 1.20 + SD Hot-Load Verified" />
  <img src="https://img.shields.io/badge/Nikon_Z8-C_3.11_6--Layer_QEMU_Verified-2C3E4A?style=flat-square&labelColor=17171A" alt="Z8 C 3.11 6-Layer QEMU Verified" />
  <img src="https://img.shields.io/badge/Dual_EXPEED_6-Z7II_%2F_Z6II_Experimental-8A5A2B?style=flat-square&labelColor=17171A" alt="Dual EXPEED 6 Experimental" />
  <img src="https://img.shields.io/badge/Latency-%2B0.0_ms_Native_IPU-3F3F46?style=flat-square&labelColor=17171A" alt="Zero Latency" />
  <img src="https://img.shields.io/badge/License-CC_BY--NC--SA_4.0_%2B_Commercial_Photo-6B5B45?style=flat-square&labelColor=17171A" alt="License" />
</p>

> **100% Clean-Room Release**：本仓库包含 **0 字节** 尼康原厂固件、原厂指令、解密密钥、原厂模型头或成品 `.zplugin`。所有目标二进制均在用户本地通过 **纯 Python 3.10+ & NumPy（无需 PyTorch）** 基于用户自己的相机备份确定性组装并通过全量 SHA-256 / 离线回放完整性校验。

> **v1.5.0（默认内置 `V4.1 · WiSE-FT a55`）** · `model/weights/furrykon_754_v4_1_weights_fp16.npz` SHA-256 `7522e4dc2c767ed17edfb916ff06500e9978de87c27f3e35df58a55c5d0d9bd7`（向下完整保留黄金实机基线 `V3.3C`，可通过 `--model-version v3.3c` / `--mode v33c` 随时切回） · `model/weights/furrykon_754_v3_3c_designB_curves.json` (LF) SHA-256 `364788fbe86fc7e02cc0408900295df8ea394f2b50c76e83d344d8a5d636a9f9`
>
> 随附的 `mksappatch.py` 基于 [ZFlashCore a4e9eb9](https://github.com/AnyZcam/ZFlashCore/blob/a4e9eb9/host/mksappatch.py)，含两处 Z5II C 1.20 扩展，即 `FW_VERSIONS` 和 NOR EG `EXTENTS`。公开载荷目录仍登记 C 1.10，设备端检查不能代替主机端完整 EG 哈希验证。升级工具链前应单独确认载荷兼容性。
> **⚠️ 上游 `ZFlashCore v0.2.1` 已知问题提醒**：在 Z5II `C 1.20` 上使用上游 `0.2.1` 刷写成功后，首次查询 `history` 会因上游 `payload/history_mixed.c:29` 仍比对旧目录版本号而报 `HISTORY state=orphaned revertable=no`（`detail=10`）。**切勿执行 `history purge`**，建议保留现有归档等待上游 [AnyZcam/ZFlashCore#1](https://github.com/AnyZcam/ZFlashCore/issues/1) 修复，详见 [安全刷写手册](docs/03_z5ii_backup_build_flash_guide.md)。
> **Commercial Photography Friendly**：基于 `CC BY-NC-SA 4.0` 附带 [商业摄影豁免 (`EXCEPTIONS.md`)](EXCEPTIONS.md)——摄影师可**免费用于商拍与接单**，严禁倒卖固件包或收费代刷。

> [!IMPORTANT]
> **同一个角色换一个场次，还能认出来吗？** EXPEED 7 V4/V5 和实验性双 EXPEED 6 都缺跨场次、跨角色样本，尤其需要新兽设的中远景、困难光线和同场空景。[OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) 坚持公开仓零原图、严格非生成式 AF 专用、毛主随时可撤回（跨品牌开放兽装数据标注交流 QQ 群：**`1138899741`**）。先看[毛主 60 秒大白话说明](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md)。
>
> **Can AF follow a familiar face at a new event?** Both EXPEED 7 V4/V5 and experimental Dual EXPEED 6 need more characters and venues, especially distant shots, difficult lighting and empty scenes. [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) keeps originals out of public Git, limits use to non-generative AF and lets fursuiters withdraw at any time (Cross-brand open fursuit data & labeling QQ Group: **`1138899741`**). [60-second FAQ](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md)

---

<a id="zh"></a>

## 简体中文

### 这是什么？为什么做它？

在漫展或外景拍摄兽装（Fursuit）时，原厂相机的「人物 / 动物」AI 对焦面对日系二次元大眼、毛绒刘海遮眼、写实兽或卡通狼/狐/猫/龙，往往不是脱焦就是误吸兽耳、鼻尖或背景路人。

**FurryKON** 为 Nikon Z5II C 1.20 提供机内兽装对焦和双眼切换。支持范围以原厂 EG 完整哈希匹配为准。菜单文案覆盖简体中文、繁体中文、英文和日文四种语言。前三种显示 `Furry`，日文显示 `ケモノ`。其他语言保留原厂飞机文案，图标与顺序仍会变化。
- 复用原厂 `PCNNP 754`（飞机）槽位（`1,540,736 B`，Z5II 与 Z8 逐字节一致），**完整保留原厂人物、动物、鸟类、车辆对焦 0 回归**；
- **`+0.0 ms` 额外推理延迟**：完全在 EXPEED 7 IPU 协处理器原位运行；
- 打通 **硬件动态 ROI 变焦 × 129 点原厂 Gamma LUT × IPU BA2 全局 Top-32 × ARM64 防跳追踪器 × 取景器原生 `< >` 左右切眼** 五层软硬件协同闭环；
- **`v1.5.0` 全线默认升级 `V4.1 (WiSE-FT a55)` 同槽帕累托前沿模型**：38 场饱和研发收口（`0.45·V3.3C + 0.55·V41_B`），100% 锁死原厂 `5,681` 指令骨架与 `valopt_g25_35` 曲线（`0 NaN/Inf/Subnormal`、`xor_bits=0`）。同口径 129 点 LUT + 8,000 帧 R82 离线比特精确仿真中：**Eye AP50 `36.79% → 40.52% (+3.73 pp)`**、**Zero-FP `89.87% → 91.14%`**、**大光圈重度失焦起跳 `0.54% → 6.45% (12×)`**、**慢帧头宽抖动 `21.60% → 14.80% (-31.5%)`**，且眼框宽度中位值 `11.31 px`（零缩框，规避 PDAF 近飘）；向下完整保留已实机验证的 `V3.3C`（`--model-version v3.3c`）；
- **`v1.4.0+` 一次部署 · 免重刷 SD 卡模型热切（`--with-sd-hotload`，实机验证）**：LiveView 实时取景下插卡约 `~0.16 s` 无感切换 `V4.1` / `V3.3C` / Kiger 等同骨架自训模型或原厂飞机（内置白名单已新增 `V4.1` 载荷 `0x2AD63642`），拔卡或放 `SAFE.FLAG` 自动回滚回 ROM。

---

### 1. EXPEED 7 QEMU 固件模拟界面截屏（中 / 英双语 · 原生 `1024×682` LCD 输出）

以下界面全部由 **EXPEED 7 QEMU（`z8-qemu`，运行真实尼康固件、`z8_unk=0, z9_unk=0, panics=0`）** 实时渲染导出，展示最终定稿的 **1px 细描边 V1 狼头图标**、`Furry`（日语 `ケモノ`）主菜单与 `i` 菜单第 2 位排序，以及实时取景顶部 OSD 狼头徽标（完整保留原厂人/动物/鸟/车辆）：

#### 简体中文真实固件界面
<table>
  <tr>
    <td width="33.3%"><img src="docs/assets/qemu/04_zh_subject_menu.png" alt="中文：AF/MF拍摄对象侦测选项第2位 Furry" width="100%" /></td>
    <td width="33.3%"><img src="docs/assets/qemu/05_zh_photo_menu_selected.png" alt="中文：照片拍摄菜单选中狼头图标" width="100%" /></td>
    <td width="33.3%"><img src="docs/assets/qemu/03_en_liveview_or_imenu.png" alt="实时取景顶部 1px 描边狼头 OSD 徽标" width="100%" /></td>
  </tr>
  <tr>
    <td align="center"><sub><b>① 拍摄对象侦测选项</b><br>第 2 位 <code>Furry</code> + V1 狼头</sub></td>
    <td align="center"><sub><b>② 照片拍摄菜单</b><br>右侧同步显示狼头图标</sub></td>
    <td align="center"><sub><b>③ 实时取景 HUD</b><br>顶部 1px 描边狼头 OSD 徽标</sub></td>
  </tr>
</table>

#### English Real Firmware UI (QEMU Hardware-Accurate LCD Output)
<table>
  <tr>
    <td width="33.3%"><img src="docs/assets/qemu/01_en_subject_menu.png" alt="English: AF/MF subject detection options #2 Furry" width="100%" /></td>
    <td width="33.3%"><img src="docs/assets/qemu/02_en_photo_menu_selected.png" alt="English: PHOTO SHOOTING MENU wolf icon selected" width="100%" /></td>
    <td width="33.3%"><img src="docs/assets/qemu/03_en_liveview_or_imenu.png" alt="LiveView top wolf OSD badge" width="100%" /></td>
  </tr>
  <tr>
    <td align="center"><sub><b>① Subject Detection Options</b><br>#2 Slot <code>Furry</code> + Wolf Icon</sub></td>
    <td align="center"><sub><b>② Photo Shooting Menu</b><br>Active Wolf Icon Indicator</sub></td>
    <td align="center"><sub><b>③ LiveView HUD</b><br>Top 1px-Outline Wolf OSD Badge</sub></td>
  </tr>
</table>

---

### 2. 真实 Nikon Z5II (C 1.20) 实机动态追焦实录 & 全焦段全景

以下动图与实拍均直接采集自真实 **Nikon Z5II（C 1.20）** USB-C 实时取景流与硬件遥测 `af_trace.jsonl` 精确绿框坐标（背景经 FPW 轮廓精准抠图羽化做光学焦外虚化保护室内隐私，**兽装主体与机内对焦框 100% 真实无修饰**）：

#### 主推实机演示：50–70mm 中焦平滑横移追焦（全程 0 丢框稳咬兽眼）
<p align="center">
  <img src="docs/assets/real_af_demo_A_mid_pan.gif" alt="Real Nikon Z5II 50-70mm Mid-Range Smooth Pan AF Tracking" width="76%" />
</p>

#### 更多真实场景动态演示：中焦变焦推进（`21 → 49 px`） & 全画幅大跨度移镜（`386 px`）
<table>
  <tr>
    <td width="50%"><img src="docs/assets/real_af_demo_B_mid_zoom.gif" alt="Real Z5II Mid-Range Zoom and Eye Lock" width="100%" /></td>
    <td width="50%"><img src="docs/assets/real_af_demo_C_wide_sweep.gif" alt="Real Z5II Full-Frame Mid-Focal Sweep" width="100%" /></td>
  </tr>
  <tr>
    <td align="center"><sub><b>中焦变焦推进锁眼</b>（眼框 <code>21 px → 49 px</code> 无缝咬死）</sub></td>
    <td align="center"><sub><b>全画幅大跨度平移</b>（<code>386 px</code> 跨度 0 丢框稳锁）</sub></td>
  </tr>
</table>

#### 四大焦段实机全景（近景巨眼外圈 · 中景 99.85% · 24mm 广角 `9×7 px` 动态 ROI 芝麻眼 · 正脸双眼 Stage 2C `< >` 切眼）
<p align="center">
  <img src="docs/assets/real_af_showcase_grid.png" alt="Real Nikon Z5II Full-Range Hardware AF Captures" width="100%" />
</p>

---

### 3. 五层软硬件协同架构（突破“只换权重”的物理天花板）

逆向实锤单纯替换 `754` 权重会撞上四道硬件/固件硬墙（129 点暗部抬升 Gamma LUT 域差、IPU BA2 32 候选先到先得硬截断、Host Class 12 最小 `8 px` 门槛、单座舱槽导致 `195 次/分` 左右眼乒乓跳变）。通过五层精准协同，问题逐一清零：

<p align="center">
  <img src="docs/assets/expeed7_5layer_architecture.png" alt="EXPEED 7 5-Layer Full-Stack Co-Design Architecture" width="100%" />
</p>

> 完整底层机制与全模式零回归证明请见专题长文：[docs/02_z5ii_expeed7_firmware_architecture.md](docs/02_z5ii_expeed7_firmware_architecture.md)。

---

### 4. `v1.5.0` · V4.1 模型饱和研发跃升 & 14,752 帧真实 Z5II 实机基线

> **验证边界声明**：**`V4.1 (WiSE-FT a55)`** 的全套升级数据均来自 **EXPEED 7 离线比特精确 FP16-RTZ-FTZ 仿真**（129 点原厂 AF Gamma LUT + Global Top-32 + `valopt_g25_35` `min_rank=951` + 8,000 帧实拍回放缓存 R82，`0 NaN/Inf/Subnormal`、`xor_bits=0`），已通过同槽 `5,681` 指令骨架守卫与眼宽防缩审计，**物理机实拍 A/B 手感验收正在推进中**；现役 **`V3.3C`** 保持完整的 **14,752 帧真实 Nikon Z5II (C 1.20) 实机验证记录**，随时可通过 `--model-version v3.3c` 回退。

#### `V3.3C → V4.1 (WiSE-FT a55)` 四维硬核跃升总览（38 场饱和研发 · 0.7M 同槽帕累托前沿）
<p align="center">
  <img src="docs/assets/v41_upgrade_dashboard.png" alt="FurryKON V4.1 WiSE-FT a55 vs V3.3C Upgrade Dashboard" width="100%" />
</p>

| 核心指标（同口径 129 点 AF Gamma LUT + Global Top-32 + `min_rank=951`） | `V3.3C`（实机基线） | **`V4.1`（`v1.5.0` 默认）** | 提升 / 说明 |
| :--- | :---: | :---: | :--- |
| **兽眼精定位 `Eye AP50` (`IoU≥0.5`)** | `36.79%` | **`40.52%`** | **`+3.73 pp`**（同槽单模型容量墙帕累托最优） |
| **困难负样本纯净度 `Zero-FP`**（79 张路人/玩偶/真动物） | `89.87%` | **`91.14%`** | **`+1.27 pp`**（FP/图 `0.190 → 0.177`） |
| **大光圈中度失焦 `σ=4` 兽眼 AP** | `8.6%` | **`18.3%`** | **`2.1×`**（虚焦起跳更果断） |
| **大光圈重度失焦 `σ=6.5` 兽眼 AP** | `0.54%` | **`6.45%`** | **`12.0×`**（f/1.2–f/1.4 全虚焦显著改善） |
| **8,000 帧 R82 慢帧头宽抖动**（门禁 `≤17.3%`） | `21.60%` | **`14.80%` PASS** | **`-31.5%`**（连拍对焦框更稳） |
| **8,000 帧 R82 大眼续锁** / **Live405 锁眼率** | `99.43%` / `96.5%` | **`99.12%`** / **`97.3%`** | 保持高续锁并压低黑灰写实兽头漏检 |
| **EXPEED 7 PDAF 眼框宽度审计**（防 `col_span≤4` 近飘） | `10.95 px` | **`11.31 px`** (`pred/gt=0.999`) | **零缩框**，不引入近飘退化 |

<details>
<summary>📈 点击展开 V3.3C → V4.2 38 场饱和研发损失 / 验证曲线（含 54M 双教师物理容量墙实证）</summary>
<br />
<p align="center">
  <img src="docs/benchmarks/v41_training_curves.png" alt="FurryKON V3.3C to V4.2 38-Experiment Training and Teacher Curves" width="96%" />
</p>

> **双 54M 外部对照教师揭示的物理规律**：原生 `384×256` 输入的 `LRTeacher384`（54M）与 `768×512` 的 `HDTeacher768`（54M）几乎重合——`384×256` 本身仅丢约 4 颗小眼，剩余约 85% 差距来自原厂 `PCNNP 754` 锁死的 `0.7M` 参数 + stride-16 池化容量墙。因此后续远景 `8–12 px` 极小眼的跨代跃升将转向 **Z5II 动态 ROI `1.5×/1.8×` + 短遮挡持锁** 及 **Z8 副路高清复核**，而同槽单模型已在 `V4.1` 达到极佳均衡。完整 8 项消融与证伪清单见 [docs/01_model_training_retrospective.md](docs/01_model_training_retrospective.md)。
</details>

#### 14,752 帧真实 Nikon Z5II (C 1.20) 实机基线战绩（V1 → V3.3C + Stage 2B/2D）
<p align="center">
  <img src="docs/assets/benchmark_evolution_dashboard.png" alt="14,752-Frame Real Camera & 129-Point LUT Benchmark Dashboard" width="100%" />
</p>

<details>
<summary>📈 点击展开 V3.3 Group C 训练收敛曲线与 10 大工程踩坑复盘</summary>
<br />
<p align="center">
  <img src="docs/benchmarks/v3_3c_training_curves.png" alt="FurryKON V3.3 Group C Training Curves" width="88%" />
</p>
详细跨版本消融（V1 → V2 → V3.2 → V3.3A/C → 严格拦截 V3.4 → Design B 零重训低 Gate → V4.1/V4.2 38 场饱和研发）及 10 大硬核踩坑复盘请阅读：[docs/01_model_training_retrospective.md](docs/01_model_training_retrospective.md)。
</details>

---

### 5. FurryKON × FPW Studio 桌面工作站（Tier 0 · 零刷机风险 · 免换驱动 · 支持全系尼康 Z）

附带独立 Windows 原生 WebView2 桌面工作站（`studio/`）：通过开源 C# WPD/MTP 桥接直连 USB-C（**无需 Zadig / WinUSB 换驱动**），开放支持所有尼康 WPD 相机（`VID_04B0`，如 Z5II / Z8 / Z9 / Zf / Z6III / Z50II / ZR 等，多机直连时支持 `--device <机型或PID>` 指定目标机身），自动读取相机真实传感器分辨率与主体/AF 枚举，内置实时光学直方图、点击 1:1 对焦、`中 / EN` 实时双语切换及 **AF 实机轨迹与左右眼跳变录制仪**。

AF 轨迹录制对连续重复帧做字节级去重，逐帧遥测仍完整保留。三档存储可选 `WebP Dedup`（默认，压缩保存）、`Event Smart`（重点保留跳眼或掉框前后的原始 JPEG）和 `Raw Dedup`（去重后保留原始 JPEG）。

#### 如何用 `FurryKON × FPW Studio` 录制对焦调试视频与轨迹（免采集卡 · 零刷机）
1. **直连取景**：相机通过 USB-C 连接电脑（无需刷机、无需 HDMI 采集卡），运行 `studio\Launch_FurryKON_Studio.vbs` 或 `python studio\z5ii_fpw_studio.py` 启动实时取景与对焦框/直方图叠层。
2. **一键录制 AF 遥测轨迹**：在右侧面板切换好主体检测模式与 AF 区域，填写场景标签（如 `pan_edge` / `wide_24mm`）后点击 **开始录制（Record）**，即可按所选模式保存 `640×424` LiveView 画面、`af_trace.jsonl`（逐帧 `384×256` 归一化对焦框、锁眼/断连/跳变状态）与实时统计。
3. **自动出片复盘 & 录屏留档**：停止录制后自动生成 `session_summary.json`（锁眼率、掉框率、跳眼频率）以及带红/橙跳变轨迹标注的 `preview_events/` 关键错帧，并支持一键导出调试包（`studio/exports/`），用于复盘漏检/跳眼成因或抽取实机域困难帧；配合系统录屏（如 `Win+G` / OBS 捕获 Studio 窗口）即可直接输出带实时对焦框与遥测 HUD 的**可视化对焦调试视频**。

> **界面设计系统署名**：FurryKON × FPW Studio 界面采用 **FPW UIKIT（作者：折纸千野）**（暗房红黑 Obsidian / 棉纸奶白 Paper / 星夜暗红 Astro 三套光学主题 + Liquid Glass 悬浮灵动栏），已获授权使用。

#### 中文界面 · 暗房红黑主题（Obsidian Dark · ZH）
<p align="center">
  <img src="docs/assets/studio_zh_obsidian.png" alt="FurryKON × FPW Studio Chinese Obsidian Dark" width="100%" />
</p>

#### English UI · Obsidian Dark & Optical Paper Light（英文深色 / 浅色双主题实拍）
<table>
  <tr>
    <td width="50%"><img src="docs/assets/studio_en_obsidian.png" alt="Studio English Obsidian Dark" width="100%" /></td>
    <td width="50%"><img src="docs/assets/studio_en_paper.png" alt="Studio English Optical Paper Light" width="100%" /></td>
  </tr>
  <tr>
    <td align="center"><sub><b>English · Obsidian Dark</b> (<code>?lang=en&amp;theme=obsidian</code>)</sub></td>
    <td align="center"><sub><b>English · Optical Paper Light</b> (<code>?lang=en&amp;theme=paper</code>)</sub></td>
  </tr>
</table>

> 离线体验 UI 可运行 `python studio/z5ii_fpw_studio.py --demo`，也可直接用浏览器打开 `studio/fpw_studio_ui.html?demo=1`（或 `?demo=1&lang=en&theme=paper`）。实机连接指南见 [studio/README.md](studio/README.md)。

---

### 6. 快速上手（Tier 0 & Tier 1 洁净整合工具）

**种子机主只读探测** · 按 [Z6III (`C 2.01`) & Z50II (`C 1.11`) 种子机主纯只读探测与适配指南](docs/04_z6iii_z50ii_seed_testing_guide.md)运行 `probe-expeed7`，在本机比对两份 P0，检查 754 模型骨架和 Rank 表。输出请放在仓库外。

仅需 **Python 3.10+ & NumPy**（`pip install -r requirements.txt`），**无需 PyTorch**，**本地组装跨平台（Windows / macOS / Linux）**，**Z5II 推荐路径全程 0 解密密钥**。
> **上游开源刷写工具链**（0 尼康代码/密钥，`CC BY-NC-SA 4.0`）：Z5II 端制卡与安全事务刷写基于公开开源的 [AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit)（[anyz.cam](https://anyz.cam) 图形界面）、[AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore)、[AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli) 与 [AnyZcam/cardtool](https://github.com/AnyZcam/cardtool)。`studio/` 桌面工作站面向 Windows 10/11。

#### 🤖 懒人推荐：交给你的 AI Agent 从 0 到 1 引导落地
如果你使用 **Antigravity / Claude Code / OpenAI Codex / Cursor**，把本仓库交给你的 Agent 并附一句话：
> 请先完整阅读本仓库的 `AGENT_MERGE_GUIDE.md` 和 `docs/03_z5ii_backup_build_flash_guide.md`，一步步指导我确认 Z5II 固件为 `C 1.20`、准备上游开源 `AnyZcam` 工具链（含 `ZFlashCore` / `ZFlashCli` / `cardtool` 或 `ZFlashKit`）并在机身 **已核实的 SD 槽** 完成双读备份（或使用我本地原厂 `EG`），然后运行 `furrykon_cli.py` 完成洁净组装与全部 SHA-256 / 离线回放校验（如果我需要叠加其他社区 `.zplugin` / `patched.eg`，请一并按 `v1.2` 叠加与冲突分诊流程执行，未经确认不开启实验低页选项），最后给出刷写与回滚步骤（未经我明确确认绝不向相机写入任何字节）。

#### 方式 A（Tier 0 · 跨机型 EXPEED 7 模型组装）：`build-model`（兼容别名 `build-z8`）

自训 `V4.1`（`v1.5.0` 默认）与 `V3.3C` FP16 权重天生机型无关，适用于所有共享同款 `5,681` 条指令骨架的 EXPEED 7 `PCNNP 754` 机型（Z5II `C 1.20` 与 Z8 `C 3.11` 模板逐字节一致；若其他 EXPEED 7 机型仅 176 B 容器头不同但不可变指令图完全一致，可加 `--allow-compatible-header` 安全装配）。

**Z8 纯权重热加载**推荐搭配 [YCX81/z8-extended](https://github.com/YCX81/z8-extended#memory-card-layout)（由原厂 Z8 `C 3.11` 构建的 `C 4.71`）。将组装输出的 `PCNNP754_FURSUIT_V3_3C.BIN`（`V4.1` 与 `V3.3C` 沿用同文件名以兼容既有脚本，以 `assembled_manifest.json` 内的 SHA-256 区分：`V4.1` Z8M1 为 `65541f5e...19a6`）复制为卡根目录下的 `FWEXT/PCNNP754.BIN`（旧目录 `FENESTRA/`）并在扩展菜单开启 AI AF 策略开关（离线 QEMU 11.1.1 已验证卡加载器提交 `COMMITTED` 且载荷 CRC 一致，实机 IPU 识别待验收）。零刷写仅指已装兼容运行时后的权重更换。与上游协调的 `compat/furrykon/`（`--with-furrykon`）外部适配器见 [Phase 2.3 计划](ROADMAP.md)。

```bash
pip install -r requirements.txt
# 默认组装 V4.1（WiSE-FT a55），输出 pcnnp_754_fursuit_v3_3c.bin (9afc2201...) 与 PCNNP754_FURSUIT_V3_3C.BIN (65541f5e...)
python furrykon_cli.py build-model --stock-model /path/to/pcnnp_754_airplane.bin --out-dir build/model
# 如需切回已实机验证的 V3.3C 黄金基线，追加 --model-version v3.3c
# （其他 EXPEED 7 机型如仅容器头不同可附加 --allow-compatible-header；保留 build-z8 兼容别名）
```

默认使用内建 `V4.1`（可通过 `--model-version v3.3c` 切换为 `V3.3C`）。可追加 `--weights <path.npz>` 挂载完整的洁净室 PCNNP 754 FP16 权重包，建议用 `--weights-sha256 <sha256>` 核对从独立可信渠道取得的文件摘要（64 位十六进制，忽略大小写）。来源与校验状态见 `assembled_manifest.json`。外部权重仅供离线组装，`build-z5ii` 不接受 `--weights` 参数。

#### 方式 B（Tier 1 · 零密钥本地构包）：Nikon Z5II C 1.20 满血 `.zplugin` 一键组装与完整性校验
```bash
pip install -r requirements.txt

# 1. 校验你通过 AnyZcam ZFlashCore (dev_extract) + ZFlashCli nor-pull 双读备份的 128 MiB 明文 P0 镜像
# 同机双读比较全部字节。单独使用 --eg 仅允许离线构包。
python furrykon_cli.py verify-dump --p0 backups/P0_read1.bin --p0-second backups/P0_read2.bin

# 2. 一键完成 V4.1 权重注入 + 低 Gate 曲线 + Stage 2A/2B/2D BH-02d + 图标菜单 + SAPLUGIN v6 离线回放校验
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --profile z5ii-full --out-dir build/z5ii
# 如需复现 14,752 帧已实机验证的 V3.3C 黄金基线（EG 5ea6af53...4fed），显式传入 --model-version v3.3c

# 可选：切出原厂 EG 并核对 SHA-256。默认 flash eg 成功后会清除 NAND 回滚历史。
python furrykon_cli.py extract-eg --p0 backups/P0_read1.bin --out backups/stock_eg_c120.bin
```

默认的 **Stage 2D `BH-02d` Rev2** 结合双眼中点、头部中心（`+2A0`）和头宽（`+298`），消除单眼检测时隐时现引起的高频左右跳眼。仍可用原生 `< >` 切眼，主眼 `Role 1` 同步更新，按 `OK` 取消。

| `--profile` 配置档 | 包含特性 | 适用场景 |
| :--- | :--- | :--- |
| **`z5ii-full`** *(默认)* | **`V4.1`（默认；传 `--model-version v3.3c` 复现 V3.3C 实机黄金）** + `valopt_g25_35` (`0.25/0.35/0.80`) + Stage 2A + Stage 2B (BA2 Top-32 + 动态 ROI `1.5×/1.8×`) + **Stage 2D `BH-02d` 双眼防跳** + 狼头图标 & 第 2 位菜单 | **主力推荐配置**（`V3.3C` 默认图标黄金 EG `5ea6af53...4fed` / `.zplugin` `aebfaa5e...4ae0`） |
| `z5ii-full-g20_30` | 同上，启用极限远景小眼曲线表（`0.20/0.30/0.80`） | 极远距离广角小兽眼极限压榨 |
| `z5ii-bh02c` | `valopt_g25_35` + Stage 2A/2B + Stage 2C `BH-02c` | 回退到 v1.0.5 / v1.0.6 的完整配置 |
| `z5ii-model-only` | 仅替换 `PCNNP 754` + 原厂 BA2 兼容表（`0.30/0.50/0.80`），0 代码/0 UI 改动 | 最小化尝鲜 |

> **实拍推荐对焦设定（Z5II `v1.1.0` 实机验证）**：对焦模式设为 **`AF-C`**、主体侦测选 **`Furry`**；**单兽头 / 移动跟拍**使用 **自动区域 AF**（`BH-02d` 0 乒乓跳），**多兽头同框合照（3 人及以上）**强烈推荐切换为原厂 **「3D 跟踪 + `Furry`」**（或宽区域 `S/C1` / 自动区域拨方向键选主），可显著提升锁定稳定性、避免等大兽头间自动互抢。

> 可通过 `--icons-dir <DIR>` 替换为你的自定义 4 规格 8-bit 灰度 PNG 图标。完整上游制卡（MBR+FAT32、机身 **已核实的 SD 槽**）、双读备份、首次安装 vs 升级刷写与 `revert` 一键回滚手册见 [docs/03_z5ii_backup_build_flash_guide.md](docs/03_z5ii_backup_build_flash_guide.md)。

> USB 断线但仍有电时严禁抠电池。正常退出、断线和真实断电的处理见[事务恢复](docs/03_z5ii_backup_build_flash_guide.md)。

#### Z5II v1.4.0+ · 一次部署，免重刷 SD 卡模型热切（Stage B4-2 · 实机验证）

如果你希望以后在 **`V4.1` / `V3.3C`**、**Kiger** 等同骨架自训模型或原厂**飞机**之间随时热切，不再进 SAPP 重刷固件，只需在构建 Z5II 插件时加上 `--with-sd-hotload`（别名 `--with-sd-loader-b41`）：

```bash
# 1. 构建带 SD 热切引擎的 Z5II 插件（49 单元；默认写入 V4.1 作为 ROM 底包，也可加 --model-version v3.3c）
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --profile z5ii-full --with-sd-hotload --out-dir ../z5ii-build
# 默认产物：z5ii-fursuit-v4_1-stage2d-bh02d-c120-sd-b41.zplugin（49 单元；v1.5.0 PIC 内置白名单支持原厂飞机 / V3.3C / V4.1）

# 2. 用 prepare-z5ii-sd 校验并往 exFAT 存储卡写入热切包（--out-dir 必须指向仓库外或 SD 卡根目录）
# 2a) 一键制作 V4.1 热切卡（默认 --mode v4.1，自动写 REQ='1'，已刷旧版 SD 热切底座的机主可直接免重刷升级体验 V4.1！）
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --mode v4.1 --out-dir E:\
# 2b) 切回 V3.3C 或原厂飞机（自动写 REQ='1'）
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --mode stock --out-dir E:\
# 2c) 热切任意同骨架自训模型（如 Kiger / 自训 .npz，自动离线核对 5,658 段骨架 + 714,372 个 FP16 并写 REQ='3'）
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --weights /path/to/custom_754.npz --out-dir E:\
# 2d) 或直接校验并写入已有 1,540,614 B Z8M1 模型文件（--z8m1）
python furrykon_cli.py prepare-z5ii-sd --z8m1 /path/to/PCNNP754_CUSTOM.BIN --out-dir E:\
# 2e) 应急旁路/回滚卡（仅在根目录放一个空 SAFE.FLAG）
python furrykon_cli.py prepare-z5ii-sd --safe-flag --out-dir E:\
```

- **实机表现（Nikon Z5II `C 1.20` 实测通过）**：LiveView 30 Hz 取景状态下无需关机、无需切菜单，插卡约 `~142–169 ms` 闭门（约拦截 4–5 帧、肉眼几乎无感）即完成模型热切；**直接拔卡**或放一张含 `SAFE.FLAG` 的卡，约 `~156–169 ms` 自动回滚回机内 ROM 模型。
- **每次开机一轮热切规则（必读）**：一旦拔卡回滚、插入 `SAFE.FLAG`、或触发异常锁入 `SAFE` / `REJECTED`，热切后台任务会在本次开机内安全退出；**如需再热切下一张模型卡，将相机开关机重启一次即可**。
- **双卡格式与 `SAFE.FLAG` 规则**：插入机身的存储卡必须**均为 exFAT**（或只插一张 exFAT 卡、另一槽留空；FAT32 会因 8.3 文件名限制拒绝 `SAFE.FLAG` 探测并返回 `0x80001001` 锁入 `SAFE`）。`prepare-z5ii-sd` 写入目录时若检测到已有 `SAFE.FLAG` 会给出警告但**绝不自动删除**，需你手动移除后才会热切。
- **请求档位与双重校验**：`prepare-z5ii-sd` 默认 `--req auto`（`v1.5.0` 内置白名单 `V4.1` / `V3.3C` / 原厂飞机写 `1`；若你的相机里刷的是 `v1.4.0` 旧版 `b41-04593ae2` 热切引擎，升级体验 `V4.1` 时显式加 `--req 3` 即可零重刷直接热切；其他合法同骨架自定义模型自动写 `3`；测试强制重刷同模型可显式传 `--req 2`）；主机与相机双重核对 5,658 段骨架 + 714,372 个 FP16 权重 + 64-bit 读回校验，任何不匹配自动拒载并保持 ROM 不变。
- **只读诊断（Windows WPD · 不导出任意内存）**：首次在 Windows 上先编译一次桥接（`pwsh -NoProfile -ExecutionPolicy Bypass -File studio\bridge\build_bridge.ps1`，或直接双击运行一次 `studio\Launch_FurryKON_Studio.vbs`），即可插上 USB-C 运行 `python studio/z5ii_ptp_companion.py sd-diag`（加 `--json` 输出完整 64 条事件环）或打开 `FurryKON × FPW Studio` 查看版本号（`FurryKON v1.4.0-sd-rw` / `b41-187b44b7`）、生效模型 CRC32（`V4.1` = `0x2AD63642`、`V3.3C` = `0xEEDC884B`）、闭门耗时、Pool 0 内存水位和 32-bit 诊断位图（详见 [studio/README.md](studio/README.md)）。另提供 `--with-sd-loader-ro` 纯只读观测模式（零写 754）。

#### Z5II v1.2 · 离线叠加与代码重定位

保留 v1.1.0 四套原厂输出。始终提供纯原厂 `--p0` 或 `--eg`，再任选一个第三方输入。以下两条命令各自独立（建议把备份与第三方输入放在仓库外或 `backups/` 目录，切勿提交到 Git）。

```bash
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --stack-zplugin other.zplugin --out-dir build/stack
python furrykon_cli.py build-z5ii --eg backups/stock_eg_c120.bin --base-eg patched.eg --no-ui --out-dir build/base
```

构建器按[补丁契约](z5ii/patch_manifest.json)核对目标字节，在可执行区寻找空位，最终生成一个从原厂到组合结果的插件（默认命名为 `<profile>-custom-c120.zplugin`，如 `z5ii-full-custom-c120.zplugin`；在同一目录测试多种组合时建议加 `--out <自定义文件名.zplugin>` 避免互相覆盖）。有可用安装历史时，`revert` 一次撤销两层（若当前使用上游 `ZFlashCore 0.2.1` 遇 `archive=orphan`，请先备妥 `stock_eg_c120.bin` 按手册第五节处理）。请先审查第三方来源，离线回放无法验证对焦行为。

| 冲突位置 | 处理办法 |
| --- | --- |
| 字符串、图标或菜单 | `--no-ui` 保留第三方界面（机内 754 槽将显示原厂「飞机」或第三方 UI，不会出现 `Furry`/狼头） |
| BA2 解码区 | `--no-ba2` 跳过 Top-32 并自动改用 0.30/0.50/0.80 曲线 |
| AF 钩子或启动栈 | `--no-af-hooks` 跳过全部 AF 代码和 BSS 分配。仅在独立实验中显式用 `--allow-low-bss-page` 尝试低页 |
| 模型或排序表 | 停止构建，换用未占用该槽的输入 |

`z5ii-model-only` 拒绝冗余跳过参数。发生冲突请按报错的层名、VA、EG 偏移、NOR 单元、摘要与附带重试提示定位，详见[操作手册](docs/03_z5ii_backup_build_flash_guide.md)。叠加或跳过模块的结果不沿用实机黄金标记。

#### 方式 C（Z8 C 3.11 离线构包）

```bash
python furrykon_cli.py build-z8-plugin --eg stock_z8_c311_main.bin --profile z8-full --out-dir ../z8-build
```

也可用 `--p0` 提供 128 MiB 备份。构建器校验原厂 MAIN，按 [Z8 清单](z8/patch_manifest.json) 生成 `.zplugin` 和 JSON 报告，并针对原厂输入回放 SAPLUGIN v6。

| 配置 | 写入内容 |
| --- | --- |
| `z8-full`（默认） | `V4.1`（默认；传 `--model-version v3.3c` 切回 V3.3C）与 `valopt_g25_35` 排序表、BA2 Top-32（单元 499）、动态 ROI、Stage 2A、BH-02d 和 Z8 界面 |
| `z8-full-g20_30` | 六层相同，排序表改用 `valopt_g20_30` |
| `z8-core` | 仅模型与排序表、BA2 和界面，保留 AF 代码与 `.bss` |
| `z8-model-only` | 仅模型与原厂兼容排序表（0.30/0.50/0.80） |

叠加时另选 `--stack-zplugin` 或 `--base-eg`。冲突时可用 `--no-ui` 保留界面，`--no-ba2` 恢复原厂兼容阈值，或 `--no-af-hooks` 跳过 AF 代码和扩页。代码区可重定位，`.bss` 从原厂长度起共可向上扩两页，第三页会触及启动栈。核心版拒绝重复跳过 AF，仅模型版拒绝所有跳过开关。

**验证范围**　四种配置均通过离线回放。Unicorn 验证了 AF 指令路径，QEMU 11.1.1 验证了 `z8-full` 首选地址与重定位两种布局的冷启动、实时取景和照片菜单第二行的狼头与 `ケモノ`。Z8 实机 AF 和 CFexpress SAPP 回退仍待验收。

---

<a id="dual-expeed6"></a>

### 🧪 双 EXPEED 6（Nikon Z7 II / Z6 II）实验性研究预览

> **⚠️ 实验性预览声明**：`experimental/dual_expeed6/` 仅提供 **100% 洁净室纯整数权重（`.npz`）、规格（`.json`）、Python/NumPy 参考推理与导出工具、以及原创 C99 `ARMv7-A SMLAD` 内核**，**不含未经真机验证的相机 `.BIN` 固件**，目前尚未在物理 Z7 II / Z6 II 机身上运行实拍。

EXPEED 6 没有可编程专用 NPU，机内自定义主体识别需运行在无浮点的双 ARMv7-A CPU 上。面向 **常规中长焦兽装构图（兽头长边占画面短边 `10%–55%`）**，我们设计了 **三段式纯整数极速级联**：`Stage 1 全图粗提议（Top-4）→ Stage 1.5 原生 384×256 裁 32×32（1.5× 语境）高清真头复核与框微调 → Stage 2 64×64 眼网`，配合「**稳头优先、强眼接管、不可靠退头**」策略，并通过了 ARMv7-A `Cortex-A7/A9` 软浮点实编译 `SMLAD` 0-bit 离线一致性核验：

| 模型路线（均含 40 B 级联控制块） | 输入格式 | 最坏 MAC / 部署体积 | 未见 4 场常规头召回 (S/U) | 常规门控眼 AP (S/U) | 命中眼误差 P50 | 空景 ZFP (S/U) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| **`B2-PureFix+V32`（彩色）** | `144×96` BGR + `384×256` 原生裁块 | `5.77M` / `63.7 KB` | `39.5% / 42.0%`（头 AP `37.4/41.1%`） | `37.9% / 47.2%`（10% 误报 `50.4%`） | `1.60 / 2.38 px` | `92.4% / 96.2%` |
| **`G4+V32`（Z7 II 原生灰度）** | `384×256` 单字节 `Y8`（384 点亮度表 + 双增益 `4×4` 对比度编码） | `7.96M` / `68.5 KB` | `44.4% / 28.4%`（头 AP `39.8/20.9%`） | `28.3% / 23.3%` | `2.30 / 3.44 px` | `89.9% / 88.6%` |

*注：上表为 81 张常规构图 + 79 张负图上的离线事后诊断（头 `IoU≥0.50`、眼 `IoU≥0.30`），用于说明当前离线能力边界，不能直接等同于实机连续 AF-C 合焦率。另提供 `low / normal / high` 三档灵敏度开关供不同场次试测；详尽对比、社区 E6 参照与 C99 移植细节见 [experimental/dual_expeed6/README.md](experimental/dual_expeed6/README.md)。*

```bash
# 1. 校验 4 份洁净室资产及重建部署流 SHA-256（零 PyTorch）
python -B -O experimental/dual_expeed6/e6_ref_infer.py verify

# 2. 在本地任意照片上运行 0-bit 纯整数三段式级联并输出可视化框图
python -B -O experimental/dual_expeed6/e6_ref_infer.py infer --model gray --image sample.jpg --save-vis out.png

# 3. 确定性导出纯整数二进制流或可直接 #include 的 C 头文件数组（输出目录须在仓库外）
python -B -O experimental/dual_expeed6/e6_ref_infer.py export --model gray --format c-header --out-dir /tmp/e6_export
```

**正在招募 Nikon Z7 II / Z6 II 真机共测者与开源插件开发者**：协助验证原生 `384×256 Y8` / 彩色帧读出、副 E6 双核实测耗时、三档灵敏度实拍表现与原厂 AF-C 闭环合焦（详见 [招募帖 Discussion #4](https://github.com/ye602a/FurryKON/discussions/4)）。

---

### 🤝 突破当前瓶颈：我们的 4 个真实困境与你的共创助力

> **深度实证复盘**：关于 12,706 帧 Z5II `v1.1.0` 多兽头自动区域实测、为什么我们克制地选择不强行魔改自动区域粘滞、Issue #5 深嵌兽眼 PDAF 机理，以及完整的 4 大现实瓶颈拆解，请阅读专题长文 **[docs/05_auto_area_multi_fursuit_and_bottlenecks.md](docs/05_auto_area_multi_fursuit_and_bottlenecks.md)**。

| 当前真实困境 | 卡在哪里？ | 最需要你的帮助 |
| :--- | :--- | :--- |
| **1. 跨场次数据不足（核心瓶颈）** | Z5II 固件层 5 层协同已逼近安全天花板，远景 `10–13 px` 小眼抖动、微糊与 Kig/写实/新兽设泛化只能靠 **V4 数据与模型** 治本 | 通过 [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)（[60 秒说明](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md)）或 QQ 群 **`1138899741`** 贡献中远景/困难光线/新兽设样片与 Studio 调试包 |
| **2. 自动区域多人固件安全边界** | 离线算法已验证可大幅压降跨头跳，但现有安全工作页已满且缺全流程真机并发验证，坚持安全优先不冒险硬刷（多人合照推荐用原厂 **`AF-C + 3D 跟踪 + Furry`**） | 欢迎熟悉 EXPEED 7 RTOS 内存/多核仿真与底层诊断的开发者交流共建 |
| **3. 深嵌兽眼 PDAF 缺成对 RAW** | [Issue #5](https://github.com/ye602a/FurryKON/issues/5) 机理已锁定，但缺同机位“单点准焦 vs 主体侦测前焦”的成对 `.NEF` RAW | 遇到深嵌眼片前焦的摄影师在 [Issue #5](https://github.com/ye602a/FurryKON/issues/5) 协助提供成对对比样本 |
| **4. 跨机型缺物理机身实测** | 无物理 Z6III / Z50II / Z7 II / Z6 II 机身，绝不盲发未验证刷机包 | Z6III (`C 2.01`) / Z50II (`C 1.11`) 机主跑只读 `probe-expeed7` 到 [Discussion #6](https://github.com/ye602a/FurryKON/discussions/6) 贴 `probe_report.json`（禁传 `.bin`）；Z7 II / Z6 II 机主到 [Discussion #4](https://github.com/ye602a/FurryKON/discussions/4) 共测 |

**Z6III / Z50II 机主**可按[只读指南](docs/04_z6iii_z50ii_seed_testing_guide.md)参与。请只在 GitHub Discussions 分享 `probe-expeed7` 生成的 `probe_report.json` 文本，所有 `.bin` 均留在本机。

**毛主和兽装摄影师最能帮上忙。** 同一场拍摄里，一张漏检和一张相似构图的成功样片就很有用。先读[毛主 60 秒大白话说明](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md)，再按独立上游 [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) 的授权与脱敏流程参与，或加入跨品牌开放兽装数据标注交流 QQ 群 **`1138899741`** 一起讨论协作。请勿在公开 Issue 张贴原图或调试包。

- 新兽设，尤其是 K 系兽头、写实、异形、黑白高反差和戴饰品的角色。
- 中长焦常规构图与漫展远景，尤其是兽头长边约占画面短边 `10%–35%` 的照片。
- 逆光、暗场、舞台、微糊、裁边的样片，以及容易被误认的真人路人、玩偶和背包。
- 用 **FurryKON × FPW Studio** 录下的真实漏检或跳眼调试包，尽量保留出错前后的连续帧。

**Nikon Z7 II / Z6 II 机主和 EXPEED 6 开发者**可以从[双 EXPEED 6 研究预览](experimental/dual_expeed6/)开始，协助核对帧格式、实拍误报与镜头合焦。当前仅供离线使用。

**Sony、Canon、Fujifilm 等跨品牌 AI 对焦开发者**欢迎到 [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) 共建身、头、眼标注规范，约定清洗、场次划分和难负例配比，让不同品牌能够复用同一套评测方法。

---

### 7. 计划线路图（Roadmap）

Z5II C 1.20 已有实机验证记录。Z8 C 3.11 六层构包已通过离线与模拟验证，实机验收待完成。后续计划见 [ROADMAP.md](ROADMAP.md)。

| 阶段 / 方向 | 优先级 | 核心目标与技术路径 |
| :--- | :---: | :--- |
| **1. 双引擎底层离线工具链（实证优先）** | ⭐⭐⭐⭐⭐ 基础设施 | 建设 `PCNNP 754` 逐比特仿真 + BA2 联合验证链与 `QDATA` 编解码体检工具，先在离线与硬件夹具上把数值边界摸清，再评估模型与固件改动。 |
| **2. 兽装全品类迭代（V3.5/V4/V5）与独立权重扩展包生态** | ⭐⭐⭐⭐⭐ 实用最高 | 坚守独立 `754`（`Furry`）满血主线（实证已排除 `Auto` 掩码直插 `754`、不存在的 NeuPro 第 3 槽与 `QDATA_VEH` 局部微调）；聚焦实机轨迹漏检归因、广角冷启动优化、日系/欧美/K系兽头融合消融；非兽装垂类（如 kiger 专用模型）以「纯权重轻量独立项目」发布并复用 `--weights` 洁净装配与 `FurryKON × FPW Studio`；下一代合规素材与标注协同依托独立上游跨品牌项目 [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)（含[毛主 60 秒大白话说明](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md)）。 |
| **3. Z5II 通用插件底座与单底座共存（[Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II)）** | ⭐⭐⭐⭐⭐ 生态底座 | **为什么会有互链**：在推进 Z5II 卡载扩展时，为给 Z5II 提供一座干净、可一键 `revert`、兼容上游 `Fenestra v1.0` 的通用插件底座，作者独立拆出面向全体 Z5II 摄影师的 [Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II)（沿用 Fenestra `PolyForm-NC-1.0.0`，与本仓 `CC BY-NC-SA 4.0` 严格分仓隔离）。**最新进展**：`Konestra-Z5II v0.3.0` 已在物理 Z5II `C 1.20` 完成 **9 单元 `M4` 单底座共存实机验收**（标准 Fenestra 插件与 1.54 MB 同骨架 754 热切/Safe Format/热拔回滚共存 `52/52 PASS`，纯 SD 内存瘦身实增 `+203 KiB Pool 0` + 简体中文菜单修复）；同时 **12 单元 `M5-A`（完整 `BA2` 冷重载 + 后处理/图标）已通过 Stage 1 原厂镜像 6 步冷重载真机实测**，正推进 Stage 2 完整热切与跨机型 `.ZSP` 多主体切换（`YCX81/z8-extended#13`）。 |
| **4. 远期 `48×32` 高密头研究（Gate A→D 阶梯）** | ⭐⭐⭐☆☆ 长期探索 | 已定位现有 `754` BA2 解码链路的三道硬墙，严格按 Gate A→B→C→D 阶梯推进离线原语研究（需真实硬件夹具后才验证上采样相位，不急于上机）。 |
| **[5. 双 EXPEED 6 研究预览](experimental/dual_expeed6/)** | 实验性 | Z7 II / Z6 II 彩色与灰度三段式整数参考已通过离线比对，等待原生帧、双核时延与 AF-C 实拍验证。 |

---

### 8. 仓库目录与精选文档

```text
FurryKON/
├── furrykon_cli.py                              # Tier 0 & Tier 1 一键洁净验证与本地组装 CLI
├── AGENT_MERGE_GUIDE.md                         # AI Agent 标准化自动核验与合包协议
├── model/                                       # 100% Clean-Room FP16 权重 (.npz)、曲线 (.json) 与无 PyTorch 组装器
├── experimental/dual_expeed6/                   # 双 EXPEED 6 实验性整数权重、Python 参考和 C99 内核
├── z5ii/                                        # 0 原厂字节补丁构包器、Stage B4-2 SD 热切引擎（sd_loader/）、狼头图标与上游 mksappatch
├── z8/                                          # Z8 C 3.11 六层离线补丁契约与构包器（Unicorn + QEMU 11.1.1 验证）
├── studio/                                      # FurryKON × FPW Studio · FPW UIKIT（作者：折纸千野）
├── tools/audit_cleanroom.py                     # 自动化净室防泄露安全门禁扫描器
└── docs/
    ├── 01_model_training_retrospective.md       # 精品长文 #1：模型训练演进、129 点 LUT 消融与 10 大踩坑复盘
    ├── 02_z5ii_expeed7_firmware_architecture.md # 精品长文 #2：EXPEED 7 五层协同逆向与 Stage 2A/2B/2C 工程全景
    ├── 03_z5ii_backup_build_flash_guide.md      # 精品长文 #3：Z5II C 1.20 零密钥备份、安全构包、刷写与一键回滚手册
    ├── 04_z6iii_z50ii_seed_testing_guide.md     # probe-expeed7 · Z6III / Z50II 只读双读与报告分享
    ├── 05_auto_area_multi_fursuit_and_bottlenecks.md # 精品长文 #5：12,706 帧多兽头实证复盘、PDAF 机理与当前四大瓶颈
    └── z6iii_c201_m6ga_port_notes.md            # 社区实测笔记：Nikon Z6III (C 2.01) M6GA 纯内存态移植参考
```

---

<a id="en"></a>

## English

**FurryKON** provides in-camera fursuit detection and dual-eye switching on Z5II C 1.20 with a matching stock EG digest. **`v1.5.0` defaults all CLI builds to the new `V4.1 (WiSE-FT a55)` model** (`0.45·V3.3C + 0.55·V41_B`, same `5,681`-command skeleton & `valopt_g25_35` curves, offline bit-exact verified across 129-point AF Gamma LUT + 8,000-frame R82), while preserving the 14,752-frame live-verified `V3.3C` baseline via `--model-version v3.3c`. For a **Z8 weights-only hot swap**, we recommend [YCX81/z8-extended](https://github.com/YCX81/z8-extended#memory-card-layout) C 4.71 built from stock Z8 C 3.11. Confirm that the installed runtime accepts slot 754 and Z8M1 before copying the assembled `PCNNP754_FURSUIT_V3_3C.BIN` (legacy filename retained for script compatibility; verify V4.1 Z8M1 SHA-256 `65541f5e...19a6` in `assembled_manifest.json`) to `FWEXT/PCNNP754.BIN` on the card (legacy directory `FENESTRA/`). Only subsequent weight swaps are zero-flash. The upstream card list does not currently document this file. Offline assembly is verified. The external `--with-furrykon` adapter is planned for [Phase 2.3](ROADMAP.md).

### Highlights (`v1.5.0` · V4.1 Model Upgrade + Live-Verified Z5II C 1.20 Stack)
- **`v1.5.0` Default `V4.1 (WiSE-FT a55)` Model Upgrade (Offline Bit-Exact Verified)**: Culmination of 38 controlled saturation experiments under identical `5,681`-command `PCNNP 754` skeleton & `valopt_g25_35` (`min_rank=951`, `0 NaN/Inf/Subnormal`, `xor_bits=0`). On 129-pt LUT + 8,000-frame R82 replay vs `V3.3C`: **Eye AP50 `36.79% → 40.52% (+3.73 pp)`**, **Zero-FP `89.87% → 91.14%`**, **heavy defocus `σ=6.5` Eye AP `0.54% → 6.45% (12×)`**, **slow-frame head-width jitter `21.60% → 14.80% (-31.5%)`**, and **zero eye-box shrinkage** (`11.31 px` median vs `10.95 px` on V3.3C, avoiding EXPEED 7 PDAF `col_span≤4` front-focus). Physical camera A/B validation is underway; legacy live-verified `V3.3C` remains selectable via `--model-version v3.3c`.
- **Zero-Reflash Live SD Model Hot-Loading (`v1.4.0+`, `--with-sd-hotload`, Live-Verified)**: Flash once on Z5II `C 1.20`, then hot-swap `V4.1` / `V3.3C` / Kiger same-skeleton models or stock Airplane directly from an **exFAT** SD card in ~`142–169 ms` during 30 Hz LiveView (zero reboot, zero menu toggle; ejecting the card or inserting `SAFE.FLAG` auto-restores ROM). Paired with `prepare-z5ii-sd` and read-only `0x94F0` `sd-diag` / `FurryKON × FPW Studio` diagnostics (`V4.1` `0x2AD63642` added to PIC allowlist & diagnostics).
- **Zero Regression to Stock AF**: Reuses the stock slot `PCNNP 754` (Airplane, `1,540,736 B`, byte-identical across Z8 & Z5II), leaving stock **People, Animal, Bird, and Vehicle** AF 100% untouched.
- **5-Layer Hardware/Firmware Co-Design (`z5ii-full`)**:
  1. **V3.3 Group C + `valopt_g25_35`**: FP16-RTZ-FTZ weights trained against Nikon's real 129-point nonlinear AF Gamma LUT + partial-head edge crops.
  2. **Stage 2B-1 (IPU BA2 Design B)**: Upgrades the Job-754-only 512 KiB BA2 decoder from first-come 32-slot truncation to **Global Rank Top-32**.
  3. **Stage 2B-2 (Native Dynamic ROI)**: Activates hardware `1.5× / 1.8×` Dynamic ROI zooming — locking **`7×7~9×7 px`** distant eyes continuously.
  4. **Stage 2A**: Mode-6-isolated `extent=2` (keeping shared `750` Vehicle at stock `8`) + `A+` spatial L/R eye continuity lock.
  5. **Stage 2D (`BH-02d` Rev2)** uses the paired-eye midpoint, head center (`+2A0`) and width (`+298`) to eliminate rapid left/right ping-pong when one eye flickers in and out of detection. Native `< >` eye switching, `Role 1` sync and `OK` cancel remain available.
- **Live Camera Results (`14,752` Frames)**: Outer-ring whip-pan **`91.08%`** AI lock / **`82.42%`** giant-eye lock (**`1.59%`** drops, down from `19.81%`); 24–120mm sweep **`99.85%`** continuous mid-range lock (20s, 0 drops); L/R eye ping-pong reduced from **`195/min → 0/min`**.
- **FurryKON × FPW Studio (`studio/`)**: Native Windows WebView2 LiveView, click-to-focus, RGB histogram, bilingual `ZH / EN` switch, and capture-card-free AF debugging video & telemetry trajectory recorder (`frames/` + `af_trace.jsonl` + annotated jump/drop `preview_events/` + one-click export bundle) powered by **FPW UIKIT（作者：折纸千野）** (used with permission). Byte-level deduplication of consecutive frames preserves all telemetry. Choose `WebP Dedup` (default), `Event Smart` (original JPEGs around jumps and drops) or `Raw Dedup` (original JPEGs after deduplication).

### Quick Start (Zero PyTorch · Cross-Platform CLI · Zero Vendor Bytes in Git)

For **Z6III C 2.01 and Z50II C 1.11**, follow the [read-only seed testing guide](docs/04_z6iii_z50ii_seed_testing_guide.md). `probe-expeed7` compares two P0 reads locally and checks the 754 skeleton and rank tables. Keep outputs outside the repository.

```bash
pip install -r requirements.txt

# Tier 0 — Cross-camera EXPEED 7 / Nikon Z8 C 3.11 offline Z8M1 assembly (defaults to V4.1; pass --model-version v3.3c for V3.3C)
python furrykon_cli.py build-model --stock-model /path/to/pcnnp_754_airplane.bin --out-dir build/model

# Optional for build-model / build-z8 only: --weights <path.npz> --weights-sha256 <sha256>
# Use a complete clean-room PCNNP 754 FP16 pack and an independently trusted digest. Default: bundled V4.1.

# Tier 1 (Zero Decryption Keys) — Nikon Z5II C 1.20 Verify & Full .zplugin Build (defaults to V4.1; pass --model-version v3.3c for live-verified V3.3C golden)
# Accepts either 128 MiB --p0 (via AnyZcam ZFlashCore dev_extract + ZFlashCli nor-pull) or standalone --eg stock_eg_c120.bin
python furrykon_cli.py verify-dump --p0 backups/P0_read1.bin --p0-second backups/P0_read2.bin
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --profile z5ii-full --out-dir build/z5ii
```

| Z5II `--profile` | Configuration |
| :--- | :--- |
| **`z5ii-full`** (default) | **`V4.1` (default; pass `--model-version v3.3c` for live-verified V3.3C golden)** + `valopt_g25_35` + Stage 2A + Stage 2B (Top-32 and Dynamic ROI) + Stage 2D **`BH-02d`**. V3.3C default-icon baseline is live-verified (45 units; EG `5ea6af53...4fed` / `.zplugin` `aebfaa5e...4ae0`). Add `--with-sd-hotload` (49 units) for Stage B4-2 live SD model hot-loading. |
| `z5ii-full-g20_30` | Same Stage 2D stack with `valopt_g20_30` for distant eyes. |
| `z5ii-bh02c` | Legacy rollback to the v1.0.5 / v1.0.6 full build with `valopt_g25_35` and Stage 2C `BH-02c`. |
| `z5ii-model-only` | PCNNP 754 and the stock BA2-compatible table only. No code or UI changes. |

> **Recommended In-Camera AF Settings (Live-Verified on Z5II `v1.1.0`)**: Set focus mode to **`AF-C`** with **`Furry`** subject detection. Use **Auto-Area AF** for solo/action tracking (`BH-02d` eliminates L/R eye ping-pong); for **multi-fursuit group shots (3+ subjects)**, switch to Nikon's native **3D-Tracking + `Furry`** (or Wide-Area AF `S/C1` / directional-pad subject lock in Auto-Area) to hold the intended fursuiter cleanly without cross-head hopping.

Upstream open-source flashing & card tools: [AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit) ([anyz.cam](https://anyz.cam)), [AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore), [AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli), and [AnyZcam/cardtool](https://github.com/AnyZcam/cardtool). The project observed physical slot 1. The upstream guide labels the slot differently. Verify the slot against the actual payload and camera diagram. AI Agents can follow [AGENT_MERGE_GUIDE.md](AGENT_MERGE_GUIDE.md) directly for cold-start end-to-end orchestration.

> **⚠️ Upstream `ZFlashCore v0.2.1` Known Issue (`archive=orphan`)**: On Z5II `C 1.20` (`0x00010014`), after a successful `install` (`DONE PLUGIN active`), the first `history` query with upstream `ZFlashCore 0.2.1` (`a4e9eb9` / `41095cdf`) returns `HISTORY state=orphaned revertable=no` (`detail=10`) because `payload/history_mixed.c:29` still checks `m->firmware != dev->firmware` against the catalog's `C 1.10` (`0x0001000a`) constant. **Do NOT run `history purge`** — keep the intact NAND `SAPHIST2` archive until upstream [AnyZcam/ZFlashCore#1](https://github.com/AnyZcam/ZFlashCore/issues/1) ships a fix (or use your verified `stock_eg_c120.bin` via normal `ZFlashCli flash eg` without `--force` if urgent stock recovery is required; note `flash eg` writes all 1,220 NOR units and clears NAND rollback history on success). See [docs/03_z5ii_backup_build_flash_guide.md](docs/03_z5ii_backup_build_flash_guide.md) for details.

### Z5II v1.4.0+ Live SD Model Hot-Loading (Stage B4-2 · Hardware-Verified)

Flash once with `--with-sd-hotload` (alias `--with-sd-loader-b41`, **49 units**, default output `z5ii-fursuit-v4_1-stage2d-bh02d-c120-sd-b41.zplugin`; pass `--model-version v3.3c` without `--with-sd-hotload` for the exact 45-unit `v1.1.0` golden hashes) to swap `V4.1` / `V3.3C` / Kiger same-skeleton weights or switch back to stock Airplane directly from an **exFAT** SD card during live 30 Hz LiveView (`~142–169 ms` gated swap, zero reboot, zero menu toggle; ejecting the card or inserting a `SAFE.FLAG` card automatically restores the ROM model in `~156–169 ms`).

```bash
# 1. Build the 49-unit Z5II plugin with Stage B4-2 live SD hot-loading (v1.5.0 PIC allowlists Stock, V3.3C, and V4.1)
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --profile z5ii-full --with-sd-hotload --out-dir ../z5ii-build

# 2. Validate 5,658 fixed skeleton spans + 714,372 FP16 halfwords and stage onto an exFAT SD card
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --mode v4.1 --out-dir /path/to/exfat_sd                       # V4.1 (default; pass --req 3 on older v1.4.0 camera loader)
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --mode stock --out-dir /path/to/exfat_sd                      # Stock Airplane (REQ='1')
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --weights /path/to/custom.npz --out-dir /path/to/exfat_sd   # Custom model (auto REQ='3')
python furrykon_cli.py prepare-z5ii-sd --z8m1 /path/to/PCNNP754_CUSTOM.BIN --out-dir /path/to/exfat_sd                       # Pre-assembled 1,540,614 B Z8M1
python furrykon_cli.py prepare-z5ii-sd --safe-flag --out-dir /path/to/exfat_sd                                               # Emergency SAFE.FLAG bypass/rollback

# 3. Inspect read-only live status on Windows WPD (build studio/bridge/build_bridge.ps1 once first)
python studio/z5ii_ptp_companion.py sd-diag          # summary (version, state, gate timing, commits/rollbacks, quiet_diag)
python studio/z5ii_ptp_companion.py sd-diag --json   # full parsed JSON + 64-entry ring
```

- **Build fingerprint & golden flags**: For `v1.5.0` `--with-sd-hotload` (`FurryKON v1.4.0-sd-rw` / `build_tag=b41-187b44b7`), `offline_replay_verified` must be `true` and the PIC allowlist covers `stock`, `V3.3C`, and `V4.1` (`0x2AD63642`). Note that `matches_live_verified_golden_*` intentionally tracks the 45-unit `v1.1.0` `V3.3C` baseline only.
- **One hot-load + rollback cycle per boot**: Once `SAFE` is latched (including after card-eject ROM rollback, `SAFE.FLAG`, or `0x80001001`) or `REJECTED`, the background worker exits for that boot — **power-cycle the camera (OFF → ON)** before inserting another hot-load card.
- **Dual-slot exFAT & `SAFE.FLAG` rules**: Every inserted SD card must be **exFAT** (or leave the second slot empty); a FAT32 card in either slot fails `SAFE.FLAG` 8.3 lookup with `0x80001001` and latches `SAFE`. `--req auto` writes `'1'` for allowlisted Stock/V3.3C/V4.1 (`--req 3` lets an existing `v1.4.0` `b41-04593ae2` loader hot-swap `V4.1` without reflashing), and `'3'` for arbitrary same-skeleton models (`--req 2` forces a write on matching models). `prepare-z5ii-sd` warns if `SAFE.FLAG` already exists on the card and never auto-deletes it.
- **Read-only observer option**: Pass `--with-sd-loader-ro` instead of `--with-sd-hotload` for a zero-write diagnostic build. See [studio/README.md](studio/README.md) for status codes (`ACTIVE`, `BUSY_IPU`, `0x80001001`, `FAULT_ISOLATED`).

### Z5II stacking and relocation (v1.2)

Keep the v1.1.0 stock profiles reproducible. Supply verified stock with `--p0` or `--eg`, then choose one of the following independent examples.

```bash
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --stack-zplugin other.zplugin --out-dir build/stack
python furrykon_cli.py build-z5ii --eg backups/stock_eg_c120.bin --base-eg patched.eg --no-ui --out-dir build/base
```

The [patch contract](z5ii/patch_manifest.json) describes local guards, executable caves and the boot stack ceiling. Stacked or module-skipped builds write `<profile>-custom-c120.zplugin` (e.g., `z5ii-full-custom-c120.zplugin`) by default — pass `--out` or a dedicated `--out-dir` when comparing multiple combinations. With a usable installation history, one revert removes both layers (on upstream `ZFlashCore 0.2.1` where `archive=orphan` applies, keep `stock_eg_c120.bin` ready per the safety guide). Review third-party provenance separately. Replay cannot establish AF compatibility.

On a conflict, check the layer, VA, EG offset, NOR unit, both hashes and the printed retry hint. Use `--no-ui` for UI conflicts (slot 754 keeps stock Airplane or third-party menu labels/icons instead of `Furry`/wolf), `--no-ba2` for decoder conflicts (automatic 0.30/0.50/0.80 gates), or `--no-af-hooks` for AF or BSS conflicts. Only opt into `--allow-low-bss-page` for an experimental low page when upward allocation would overlap the stack. Model and rank conflicts require a different input. The model-only profile rejects redundant skips. Stacked and skipped builds never inherit the hardware golden flags.

### Z8 C 3.11 offline plugin

```bash
python furrykon_cli.py build-z8-plugin --eg stock_z8_c311_main.bin --profile z8-full --out-dir ../z8-build
```

The [Z8 manifest](z8/patch_manifest.json) covers six layers. The default `z8-full` combines V3.3C and `valopt_g25_35`, BA2 Top-32, dynamic ROI, Stage 2A, BH-02d and UI. Choose `z8-full-g20_30` for the alternate gates, `z8-core` to omit AF hooks and BSS growth, or `z8-model-only` for the model and stock-compatible ranking table.

Supply stock MAIN or `--p0`, optionally with one of `--stack-zplugin` and `--base-eg`. AF code relocates to guarded RX space. Use `--no-ui`, `--no-ba2` (stock-compatible gates) or `--no-af-hooks` (also skips BSS allocation) for conflicts. All four profiles passed offline v6 replay. Unicorn covered AF instruction paths. QEMU verified cold boot, Live View and the photo menu for both preferred and relocated `z8-full` builds. **Physical Z8 AF and CFexpress SAPP revert remain unverified.**

---

<a id="dual-expeed6-en"></a>

### 🧪 Dual EXPEED 6 (Nikon Z7 II / Z6 II) Experimental Research Preview

> **⚠️ Experimental Preview Disclaimer**: `experimental/dual_expeed6/` ships **100% clean-room pure-integer weights (`.npz`), graph/threshold specs (`.json`), a Python/NumPy reference & exporter, and original C99 `ARMv7-A SMLAD` primitives only**. It contains **no untested camera `.BIN` binaries** and has **not yet been verified on physical Z7 II / Z6 II hardware**.

Because EXPEED 6 lacks a programmable NPU, custom subject AF runs as pure-integer ARMv7-A `SMLAD` CNNs on CPU. Targeting **typical medium/telephoto fursuit framing (head spanning `10%–55%` of the frame's short edge)**, we built a **3-stage integer cascade**: `Stage 1 Full-Frame Proposals (Top-4) → Stage 1.5 Native 384×256 Context-Padded (1.5×) 32×32 Head Verifier & Box Refiner → Stage 2 64×64 Eye Net`, paired with **head-first fallback & strong-eye takeover** and offline 0-bit parity against compiled soft-float ARMv7-A `Cortex-A7/A9` `SMLAD` code:

| Model (incl. 40 B control block) | Input Format | Worst-Case MAC / Size | Unseen 4-Shoot Normal Head Recall (S/U) | Normal Gated Eye AP (S/U) | Eye Error P50 | Empty-Frame ZFP (S/U) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| **`B2-PureFix+V32` (Color)** | `144×96` BGR + `384×256` native crops | `5.77M` / `63.7 KB` | `39.5% / 42.0%` (Head AP `37.4/41.1%`) | `37.9% / 47.2%` (`50.4%` @ 10% FP) | `1.60 / 2.38 px` | `92.4% / 96.2%` |
| **`G4+V32` (Z7 II Native Gray)** | `384×256` `Y8` (384-pt luminance LUT + dual-gain `4×4` local contrast) | `7.96M` / `68.5 KB` | `44.4% / 28.4%` (Head AP `39.8/20.9%`) | `28.3% / 23.3%` | `2.30 / 3.44 px` | `89.9% / 88.6%` |

*Offline post-hoc diagnostics on 81 normal-framing images + 79 negatives (`IoU≥0.50` head, `IoU≥0.30` eye); includes experimental `low / normal / high` sensitivity presets. See [experimental/dual_expeed6/README.md](experimental/dual_expeed6/README.md) for community comparisons, caveats, and C99 integration details, or join [Discussion #4](https://github.com/ye602a/FurryKON/discussions/4) to help test on Z7 II / Z6 II hardware.*

```bash
python -B -O experimental/dual_expeed6/e6_ref_infer.py verify
python -B -O experimental/dual_expeed6/e6_ref_infer.py infer --model gray --image sample.jpg --save-vis out.png
python -B -O experimental/dual_expeed6/e6_ref_infer.py export --model gray --format c-header --out-dir /tmp/e6_export
```

---

### 🤝 Breaking the Data Bottleneck: 4 Real Bottlenecks & How You Can Help

> **Full Research Retrospective**: See **[docs/05_auto_area_multi_fursuit_and_bottlenecks.md](docs/05_auto_area_multi_fursuit_and_bottlenecks.md)** for our 12,706-frame live Z5II `v1.1.0` multi-fursuit benchmark, why we chose engineering restraint over Auto-Area sticky firmware patches, recessed eye-mesh PDAF findings, and all four current bottlenecks.

- **1. Cross-venue data bottleneck (top priority for V4)**: Firmware-level EXPEED 7 co-design has reached its practical safety ceiling on Z5II `v1.1.0`; stabilizing distant `10–13 px` small eyes, slight blur, and Kig/realistic/new fursuit designs requires cross-venue data via [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) / QQ Group **`1138899741`**.
- **2. Safe working-RAM & concurrency limits for Auto-Area multi-subject firmware**: Offline first-principles utility hysteresis (`M3+M4`) cut cross-head jumps by `65.6%` with `0` exit stale-hold, but we refuse to risk tracker/PDAF split-brain or unverified RAM expansion (use native **`AF-C + 3D-Tracking + Furry`** for 3+ group shots). EXPEED 7 RTOS / emulator researchers are welcome to collaborate.
- **3. Paired `.NEF` RAWs for [Issue #5](https://github.com/ye602a/FurryKON/issues/5)**: Need same-tripod Single-Point (sharp eye mesh) vs Subject-Detection (front-focus on rim/nose) `.NEF` pairs before touching PDAF selection weights.
- **4. Physical multi-body hardware**: Need read-only `probe_report.json` text from Z6III (`C 2.01`) / Z50II (`C 1.11`) owners in [Discussion #6](https://github.com/ye602a/FurryKON/discussions/6) (never upload `.bin` files) and Dual EXPEED 6 testing in [Discussion #4](https://github.com/ye602a/FurryKON/discussions/4).

**Z6III and Z50II owners** can share the text of `probe_report.json` from [`probe-expeed7`](docs/04_z6iii_z50ii_seed_testing_guide.md) in GitHub Discussions. Keep every `.bin` file private.

**Fursuiters and photographers are our highest priority.** A missed shot and a successful one from the same scene can help isolate the cause. Read the [60-second FAQ](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md) and follow the consent and redaction process at [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data), or join the cross-brand open fursuit data & annotation QQ group **`1138899741`**. Keep originals and recordings out of public issues.

- New characters, especially Kig, realistic or unusual heads, high-contrast black and white markings and accessories.
- Typical telephoto compositions and distant convention shots where the head spans `10%–35%` of the frame’s short edge.
- Backlight, dim venues, stage lighting, slight blur, cropped heads and confusing negatives such as bystanders, plush toys and backpacks.
- Real misses or eye jumps recorded in **FurryKON × FPW Studio**, with frames before and after the event.

**Nikon Z7 II / Z6 II owners and EXPEED 6 developers** can start with the [Dual EXPEED 6 preview](experimental/dual_expeed6/). We need native frame checks, field reports of false locks and lens focus tests. The preview runs offline.

**AF developers working with Sony, Canon, Fujifilm and other systems** can help [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) standardize body, head and eye labels, data cleaning, session splits and hard-negative ratios across brands.

### Roadmap (Next Research Tracks)
Upcoming research tracks are listed in the [roadmap](ROADMAP.md).
1. **Dual-Engine Offline Verification Toolchains**: Bit-exact `PCNNP 754` + BA2 simulation and `QDATA` codec/shift auditing before any new firmware or model deployment.
2. **Fursuit Core Iteration (V3.5/V4/V5) & Satellite Model-Pack Ecosystem**: Keep the dedicated `PCNNP 754` (`Furry`) slot as the full-FPS, zero-regression mainline (naive `Auto` scheduler hook, mythical 3rd NeuPro slot, and partial `QDATA_VEH` fine-tuning have been empirically ruled out); focus on real-trace failure diagnosis, wide-angle cold-start, Kemono/Western/Kig-fursuit A/B ablation, and lightweight weights-only companion packs via `--weights` & `FurryKON × FPW Studio`. Upstream compliant data collection, annotation SOPs, and privacy scrubbing for future iterations are coordinated through the independent brand-agnostic project [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) (MIT License; see the [60-second plain-language FAQ for fursuiters](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md)).
3. **Z5II General Plugin Base & Single-Base Coexistence ([Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II))**: *Why cross-linked*: While building Z5II card-boot modularity, the author spun off [Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II) as an independent, subject-agnostic `Fenestra v1.0` plugin base for all Nikon Z5II (`C 1.20`) photographers (licensed under `PolyForm-NC-1.0.0` in a separate repo to keep licensing cleanly separated from FurryKON's `CC BY-NC-SA 4.0`). **Latest status**: `Konestra-Z5II v0.3.0` is now live-verified on physical Z5II `C 1.20` with **9-unit `M4` single-base coexistence** (`52/52 PASS` running portable Fenestra plugins alongside 1.54 MB same-skeleton `754` live hot-swap, Safe Format, and hot-eject ROM rollback, plus `+203 KiB Pool 0` pure-SD diet & CJK menu fix); additionally, **12-unit `M5-A`** has cleared physical Stage 1 6-step `BA2` safe cold-reload verification on Z5II, with Stage 2 full overlay & cross-body `.ZSP` multi-subject support (`YCX81/z8-extended#13`) underway.
4. **Long-Term `48×32` High-Density Head Research (Gated A→D)**: Three stock `754` BA2 hard limits have been mapped; upsampling phase verification remains paused pending real hardware output fixtures.
5. **[Dual EXPEED 6 research preview](experimental/dual_expeed6/)** for Z7 II / Z6 II. Both integer cascades match offline references. Native frames, dual-core latency and AF-C focus remain unverified.

### Repository Guide

See the [repository tree](#8-仓库目录与精选文档) and [Z6III / Z50II seed testing guide](docs/04_z6iii_z50ii_seed_testing_guide.md) for the `probe-expeed7` workflow.

### License, Credits & Disclaimer
- **License**: **CC BY-NC-SA 4.0** with [Commercial Photography Permission (`EXCEPTIONS.md`)](EXCEPTIONS.md) — free for personal and paid commercial photography; commercial resale or paid flashing services are strictly prohibited.
- **UI Kit Credit**: FurryKON × FPW Studio uses **FPW UIKIT（作者：折纸千野）** (used with permission).
- **Acknowledgements & Disclaimer**: See [NOTICE.md](NOTICE.md). Experimental firmware modification carries hardware/brick risk; users assume full responsibility.
