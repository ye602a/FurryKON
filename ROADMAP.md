# FurryKON 演进路线图 / Roadmap

> **v1.4.0 当前基线**：Nikon Z5II (`C 1.20`) 纯原厂 `z5ii-full` 与 `v1.1.0` 实机黄金逐字节一致并支持可叠加、可重定位与机器契约构包，同时新增**实机全线 PASS 的 Stage B4-2 一次部署 · 免重刷 SD 卡模型热切（`--with-sd-hotload` + `prepare-z5ii-sd` + `sd-diag` / FurryKON × FPW Studio v2 诊断）**；**Nikon Z8 (`C 3.11`) 完整六层（含双 bank + 多头筛选 `BH-02d`）已落地并通过 Unicorn 满覆盖与 `z8-qemu 11.1.1` 双布局冷启动/页表/DMA清零/菜单与三洞实跑验证（物理 Z8 实机 AF 与 CFexpress SAPP 回滚待验收）**；`v1.0.5+` 已开放跨机型 `build-model` 离线组装与多机型 `FurryKON × FPW Studio` WPD 直连。

---

## 简体中文路线图

### 三阶段计划

1. **Phase 1 · Z5II `v1.2.0`（已完成离线与 QEMU 验证）**　保留 `v1.1.0` 纯原厂黄金输出，按[补丁契约](z5ii/patch_manifest.json)支持第三方叠加、分层跳过并重定位代码。已通过原厂回放、启动栈边界与 WSL2 QEMU 映射验证，组合包与实验低址页另做实机验收。
2. **Phase 2 · Z8 完整集成**　M2.2 已实现 `build-z8-plugin` 和 [Z8 C 3.11 六层清单](z8/patch_manifest.json)，`BH-02d` 已升级为完整双 bank 乒乓缓冲与多头按 ID 筛选（与 Z5II Rev2 核心决策一致）。`z8-full`、`z8-full-g20_30`、`z8-core` 和 `z8-model-only` 均通过离线回放。Unicorn 已双布局满覆盖核对 AF 代码，QEMU 已验证 `z8-full` 原位及重定位叠加版的冷启动、EL1 页表 RX/RW 权限、启动 DMA 扩页清零、实时取景和菜单，以及 `z8-extended` 下 `FWEXT/PCNNP754.BIN` 加载提交。物理实机 AF、实体切眼按键和 CFexpress SAPP 回退待验证。
   - **Phase 2.3**　通过 [YCX81/z8-extended#13](https://github.com/YCX81/z8-extended/issues/13) 与 `YCX81` 及 Z6III 社区共建跨机型 **EXPEED 7 Subject Service RFC v0.1（`.ZSP` 通用纯数据主体包）**，取代一次性单机补丁耦合。
3. **Phase 3 · Z5II Core 2 副 NPU 调研（已完成饱和论证与路线收敛）**　四路深度审计确认全网无开源 CEVA XM6（`e_machine=0xF5`）编译器，全幅 HD 副路不可洁净室复现且超时；确定最高 ROI 主线为 **V4 同槽稳态模型 + SD 卡免重刷热切 + 单底座 `.ZSP` 多主体生态**。

### 已通关里程碑（Nikon Z5II `C 1.20` 实机验证）
- [x] **V3.3 Group C + Design B 低 Gate 曲线**：基于尼康真实 129 点非线性 AF Gamma LUT 与半头裁边训练；零重训标定 `valopt_g25_35` / `valopt_g20_30`。
- [x] **Stage 2A**：模式 6 隔离 `extent=2`（原厂 `750` 车辆 0 回归）+ 方案 `A+` 左右眼空间连续性防跳锁。
- [x] **Stage 2B-1（IPU BA2 Design B）**：在 512 KiB BA2 控制固件内为 Job `754` 专属升级全图全局 Top-32，打破原厂 32 槽先到先得截断。
- [x] **Stage 2B-2（原生硬件动态 ROI）**：模式 6 隔离启用 `1.5× / 1.8×` 硬件动态放大，实现 24mm 广角极远 `7×7 ~ 9×7 px` 芝麻眼稳锁。
- [x] **Stage 2C（`BH-02c`，全面超越 744 嫁接方案）**：零 UI 改动实现取景器原生 `< >` 切眼箭头、多重选择器/摇杆/宽区域 `Fn` 切眼、主眼 `Role 1` 自动同步、上游 3 帧抗闪回与 `OK` 键联动取消。
- [x] **Stage 2D（`BH-02d`）** 结合双眼中点、头部中心 `+2A0` 和头宽 `+298` 消除单眼闪烁引起的高频来回跳眼。`z5ii-full` 默认启用，旧版保留为 `z5ii-bh02c`。
- [x] **Stage B4-2（Z5II `C 1.20` 零重刷 SD 卡模型热切 · 物理 Z5II 实机全线 PASS）**：通过 `--with-sd-hotload`（兼容旧名 `--with-sd-loader-b41`）一次刷入洁净室 31 KiB PIC 门控热加载器（10 处纯汇编 IPU 准入/观测钩子 + `10,614 B` 5,658 段精确骨架守卫 + 714,372 半字 FP16 校验 + 64-bit NC DRAM 读回 + `0x94F0` `FKB3 v2` 脱敏只读诊断），在 LiveView 实时取景下无需重启、无需按 MENU、无需切换主体模式即可完成 `V3.3C ↔ 原厂飞机` 及 `REQ='3'` 任意同骨架自定义权重（V4 / Kiger 等）热切（IPU 闭门耗时 **`142–169 ms` / 4–5 帧**，含读卡与 1.54 MB 验签全流程 ~0.5 s，肉眼无小方格回退），热拔 SD 卡或放 `SAFE.FLAG` 即自动回滚至 ROM 基准（纯 Noop 态实时核验 NC 等于 ROM 后 0 写回瞬切 `SAFE`）；配套 `furrykon_cli.py prepare-z5ii-sd` 一键校验并生成 exFAT SD 卡热切目录（双卡槽均须使用 exFAT 或第二槽留空）。
- [x] **FurryKON × FPW Studio**：免换驱动 Windows 原生 WebView2 实时取景、单机自动直连/多机一键切换、零滚动双标签工作区、点击对焦与 AF 遥测轨迹录制工作站（FPW UIKIT（作者：折纸千野））。录制支持连续帧字节级去重、三档存储（`WebP Dedup` / `Event Smart` / `Raw Dedup`）、同步有序 JSONL 落盘与双线程高速 WebP 编码（65+ fps 实机 0 丢帧）。
- [x] **Tier 0 + Tier 1 洁净室发布与防回归底座**：跨平台本地确定性组装 CLI（`furrykon_cli.py`，支持 `build-model --weights` / `--weights-sha256` 独立权重包挂载、`probe-expeed7` 跨机型只读探测与 5,681 指令骨架强门禁）、全仓双模式（`python` / `python -O`）防回归单测与中文主版冷启动落地协议（`AGENT_MERGE_GUIDE.md`）。

### 当前待解决问题与专项攻关（Known Open Issues & Active Research）
- [ ] **多机型适配** · [Z6III (`C 2.01`) & Z50II (`C 1.11`) 种子机主纯只读探测与适配指南](docs/04_z6iii_z50ii_seed_testing_guide.md)。社区已回传 Z6III `C 2.01` 脱敏 `probe_report.json`（确认 `5,681` 骨架与 `RANK754` 100% 匹配，并验证纯内存态 `M6GA` 路径可行，后续优先评估对接 `M6GA` 插件架构）；Z50II `C 1.11` 仍待首份双读报告。
- [ ] **多兽头合照选主与远景小眼帧间稳定性（[Issue #3](https://github.com/ye602a/FurryKON/issues/3) 实测收敛）** — *已确认原厂模式正解，离线粘滞补丁暂缓上机，转入 V4 数据扩充*
  - `v1.1.0`（`BH-02d`）在 `AF-C` 下已稳健解决单兽头高频左右眼乒乓跳；在 3–5 人及以上等大兽头并排合照时，纯「自动区域 AF」无从判断拍摄意图，且小眼/轻度失焦帧容易触发自动改选邻头。
  - **实机验证与离线回放结论**：Z5II 实机验证确认，多人同框场景切换至原厂 **「3D 跟踪 + `Furry` 主体侦测」**（或宽区域 `S/C1`、自动区域下拨方向键锁定主角）即可零风险稳定锁定目标个体；离线回放同时证实，在自动区域内硬加“双头粘滞补丁（Stage 2E）”在 3+ 人合照中收益有限且放宽后易造成摇镜换主黏滞，因此 **Stage 2E 归档为离线储备暂不上机**，自动区域下的小眼/轻度失焦稳定性转由 **V4（[OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)）** 从模型根源补强。
- [ ] **深嵌兽眼片前焦 / 鼻头与眼眶抢焦（EXPEED 7 PDAF 选格 · [Issue #5](https://github.com/ye602a/FurryKON/issues/5)）** — *机理已定位，待对照 RAW 与离线对照*
  - **现象**：部分立体深嵌眼片兽头在单点 AF 下 100% 精准，而在宽区域或主体侦测开启时偶尔稳定合焦在更靠前的鼻头、眼眶或脸颊。
  - **底层实证与社区交叉印证**：离线反汇编与公开社区 EXPEED 7 对焦机理研究（[Tony-Liu217/Nikon-Z8-Expeed7-AF-Research-and-Optimization](https://github.com/Tony-Liu217/Nikon-Z8-Expeed7-AF-Research-and-Optimization)、[KFusen/expeed7-NeuralAEAF](https://github.com/KFusen/expeed7-NeuralAEAF)）共同指向同一机制——显示眼框与实际 PDAF 测距眼槽分路，窄眼框（水平跨 `≤4` 列）在精细网格下因相邻测距窗水平交叠而拉入外围前景，并走**无权重最小值（谁近听谁）**投票；同时存在头眼差退头与竖拍眼高门槛，盲目把眼框固定缩到 50% 或硬缩成单格反而容易触发极小值抢焦、跳眼退头或远景漏焦。
  - **规划解法**：结合实拍对照 RAW 核实命中路径，以 **「V4 紧贴可见眼片去外眶标注」×「仅对 `Furry` 有效眼启用的眼心距离加权多格融合（独立洁净室实现）」** 做 2×2 消融验证，不采用无条件硬缩框。

### 中长期技术演进方向（按最新实证审计与消融实验更新）
1. **「双引擎底层离线工具链（PCNNP + NeuPro-S）」** — *已初步建成，持续补充硬件夹具*
   - **PCNNP `754` 逐比特 FP16 离线仿真 + BA2 `Design B` 联合验证链（Gate A）**：基于 EXPEED 7 IPU 实证算术规则（`u8/256` 输入、16-lane RTZ/FTZ 平衡归约树），已完成同源 `744` 公开物理夹具 0-bit 对齐、Z5II `754` 离线软件回归、以及全量 800 帧实拍轨迹回放与 `--weights` 外部权重诊断管线（同输入 Z5II `754` 实机原始头部夹具仍待补充）。
   - **NeuPro-S `QDATA` 离线编解码、INT16 前向与 `pcs + extra <= 16` 校验器**：已完成 `QDATA_VEH` / `QDATA_ANI` 全 31 层分块权重编解码 0 字节差往返、35 层 INT16 前向对齐与有效移位 `pcs + extra <= 16` 门禁。
2. **「主线聚焦：兽装全品类迭代（V3.5/V4）与独立权重扩展包生态」** — *当前最高实用重心*
   - **坚守独立 `754`（`Furry`）满血主线**：实机 800 帧轨迹离线回放显示 `V3.3C + valopt_g25_35` 在相机无框样本中大部分已产生强头眼响应，下调至 `g20_30` 在无框组无增益；下一代迭代将优先区分「远距/残头弱响应补样本」与「强信号掉框的实机输入/ROI/Host 追踪排查」，避免盲目降门槛或重训。
   - **全品类与扩展包**：坚守已实机通关的 `Z5II Stage 2D BH-02d` 稳态固件底座，通过严格分桶 A/B 消融评估在零退步前提下融入 **K系兽头（Kig 兽装）**；非兽装垂直主体（例如**二次元人形头壳 / kiger 专用模型**）**不混入 FurryKON 兽装主线**，而是以「纯权重轻量独立项目」发布，直接复用 `furrykon_cli.py --weights` 与 `FurryKON × FPW Studio` 完成洁净装配与离线预诊断。
   - **上游开放数据基建（[OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)）**：下一代 `V3.5 / V4 / V5` 对漫展远景冷启、运动微糊、侧脸残头、Kig 与写实兽装的扩充及配比消融，将依托独立上游、平台无关的开源项目 **[OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)**（MIT 许可）协同推进——统一 `Body(含头) / Head / Eye` 标注规范、10 大类难负例体系、AI Agent 脱敏与全中文标注工作台（`ofaf studio`）以及「公开仓零原图 / 非生成式 AF 专用 / 毛主随时可撤回」伦理底线（详见[毛主 60 秒大白话说明](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md)）。`FurryKON` 仅作为下游消费方单向吸纳合规脱敏数据，并继续在独立的锁定盲测集上做零回归验收。
   - 开放社区自定义图标包与多版本/多机型洁净室移植 Profile（均需独立完成每版本硬件验证与哈希核对）。
3. **「Auto 自动主体模式探索」** — *三类捷径均已实证止损归档，暂不投入*
   - *已实证排除的三条路径*：① 直接改 `Auto` 调度掩码追加 IPU `754` 会与原厂 `NP VEH` 共享请求/状态槽且不继承 `mode=6` 增强；② 原厂 `NP2K` 不存在可用的“空闲第 3 模型槽”（资源 3 长度为 0、`0x17` 为空操作）；③ 冻结/近冻结骨干仅局部微调 `QDATA_VEH` 输出层承载兽装，在两轮真实 INT16 消融中证实会触发**共享目标性（objectness）硬冲突**——压低目标性则实拍头眼召回为 0，抬高目标性则导致原厂车辆类大范围误触发且兽头分类概率反向回落。
   - 未来仅在愿意投入全网联合重训（含完整多车辆数据集与 `QDATA_ANI` 协同抑制）或独立评估专用取舍时再重新立项；日常精拍主力明确保持专属 `Furry`（`754` + `Stage 2D BH-02d`）。
4. **[Track 4 · 双 EXPEED 6 实验性研究预览（Z7 II / Z6 II）](experimental/dual_expeed6/)**
   - 已完成彩色 `B2-PureFix+V32` 和面向 Z7 II 原生 `384×256 Y8` 的灰度 `G4+V32`。两者依次从四个头候选中复核并微调框，再对第一名寻找眼睛。纯整数参考与冻结 ARMv7-A `SMLAD` 验证结果在 7 帧上逐层相差 0 bit。
   - 尚未在物理 Z7 II / Z6 II 上验证。下一步与 [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) 协作补齐跨角色、跨场次和空景序列，分开校准首捕和续锁。与机主核实灰度及彩色读帧、副 E6 双核耗时、三档灵敏度和原厂 AF-C 闭环合焦。
5. **「Z5II 通用插件底座与单底座共存（[Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II)）」** — *`v0.3.0` 9 单元 `M4` 单底座已实机验收，`M5-A` 12 单元 Stage 1 已实机通过*
   - **互链缘由与边界**：在为 Z5II 寻找可长期演进、可一键 `revert` 的卡载插件底座过程中，作者将与特定拍摄题材无关的通用 `Fenestra v1.0` 底座独立拆分为 **[Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II)**（按上游 Fenestra 体系采用 `PolyForm-Noncommercial-1.0.0`，与本仓 `CC BY-NC-SA 4.0` 严格分仓解耦，面向所有 Z5II 摄影师）。
   - **当前实机进度**：`Konestra-Z5II v0.3.0` 已在物理 Z5II `C 1.20` 完成 **9 单元 `M4` 单底座共存实机验收（`52/52 PASS`）**，同一套底座即可同时运行标准 Fenestra `.wlm` 插件与 1.54 MB 同骨架 `754` 热切/Safe Format/带电热拔自动回滚，并落地纯 SD 内存瘦身（实增 `+203 KiB Pool 0`）与简体中文菜单修复；同时 **12 单元 `M5-A`**（完整 `BA2` 冷重载 + 4 狼头 + 后处理）已通过物理 Z5II Stage 1 6 步冷重载验收，正在推进 Stage 2 完整热切与 `.ZSP` 单卡多主体免拔卡切换。
6. **「远期 PCNNP 编译器扩展与 `48×32` 高密头研究（Gate B → C → D）」** — *按证据纪律暂停待物理夹具*
   - 离线审计已核验 `1104`/`710`/`1100` 的 `8xxx` 扩展结构与 4 处同 selector 混装 lane 跳连原语；同时也已实锤在现有 `754` BA2 解码器上直接追加 `48×32` 第三头会撞上输出区长度超 16 位立即数、`Object` 工作区越界覆盖 `+320` 与 18 条 Rank 曲线撞 Gate 三道硬墙。
   - 因 `8xxx` 相位排列与后处理细节在无真机物理输出夹具时存在多解，Gate B 当前按证据纪律暂停，待后续取得物理夹具后再重启 Gate B → C → D 阶梯验证。

---

## English Roadmap

> **v1.4.0 current baseline** preserves byte-identical Nikon Z5II `C 1.20` live-verified golden outputs (`v1.1.0` / `v1.2.1` stackable & relocatable), adds **live-verified Stage B4-2 zero-reflash exFAT SD model hot-loading (`--with-sd-hotload`, `prepare-z5ii-sd`, and `FKB3 v2` read-only diagnostics)**, and includes full six-layer Nikon Z8 `C 3.11` composition (including full dual-bank + multi-head `BH-02d`), verified in Unicorn and `z8-qemu 11.1.1` (physical Z8 live AF & CFexpress SAPP revert pending).

### Three phases

1. **Phase 1 · Z5II `v1.2.0` (offline & QEMU verified)** preserves `v1.1.0` stock outputs and adds contract-driven stacking, optional layers, and RX relocation with boot-stack collision guards (third-party stacked bundles and experimental low-BSS builds still require separate hardware validation).
2. **Phase 2 · Full Z8 integration** covers the [six-layer C 3.11 builder](z8/patch_manifest.json) in M2.2, including full dual-bank + multi-head `BH-02d`. All four profiles passed offline replay. Unicorn verified full dual-layout AF code paths, and QEMU verified cold boot, EL1 page-table RX/RW mappings, boot DMA `.bss` zero-init, Live View, and menus on both layouts, plus `FWEXT/PCNNP754.BIN` loader commit under compiled `z8-extended`. Physical AF, eye-switch key binding, and CFexpress SAPP revert are pending.
   - **Phase 2.3** coordinates the cross-body **EXPEED 7 Subject Service RFC v0.1 (`.ZSP` pure-data subject packs)** with `YCX81` and the Z6III community via [YCX81/z8-extended#13](https://github.com/YCX81/z8-extended/issues/13), replacing brittle one-off adapters.
3. **Phase 3 · Z5II Core 2 sub-NPU research (saturation study completed)** confirmed no open-source CEVA XM6 (`e_machine=0xF5`) compiler exists and full-frame HD sub-NPU exceeds frame budgets; mainline ROI converges on **same-slot V4 stability training + zero-reflash SD hot-load + single-base `.ZSP` multi-subject switching**.

### Completed Milestones (Live-Verified on Nikon Z5II `C 1.20`)
- [x] **V3.3 Group C + Design B Low-Gate Curves**: Trained against Nikon's real 129-point nonlinear AF Gamma LUT & partial-head crops; zero-retrain `valopt_g25_35` / `valopt_g20_30` calibration.
- [x] **Stage 2A**: Mode-6-isolated `extent=2` (0 regression on stock `750` Vehicle) + `A+` spatial L/R eye continuity lock.
- [x] **Stage 2B-1 (IPU BA2 Design B)**: 100% Job-754-isolated Global Rank Top-32 inside the 512 KiB IPU BA2 control firmware.
- [x] **Stage 2B-2 (Native Dynamic ROI)**: Mode-6-isolated `1.5× / 1.8×` hardware Dynamic ROI zoom for ultra-distant tiny eyes (`7×7 px`).
- [x] **Stage 2C (`BH-02c`, Supersedes 744 Grafting)**: Zero-UI-edit native EVF/LCD `< >` eye-switching arrows, durable multi-selector/joystick/Wide-Fn switching, unified `Role 1` promotion, upstream 3-frame anti-flicker guard, calm `1.8× / 400 ms` auto arbiter, and native `OK` cancel sync.
- [x] **Stage 2D (`BH-02d`)** uses the paired-eye midpoint, head center (`+2A0`) and width (`+298`) to eliminate rapid eye switching caused by single-eye flicker. `z5ii-bh02c` retains the previous behavior.
- [x] **Stage B4-2 (Z5II `C 1.20` Zero-Reflash Live SD Model Hot-Swap · Live-Verified on Physical Z5II)**: Opt-in `--with-sd-hotload` (alias `--with-sd-loader-b41`) adds a clean-room 31 KiB PIC gated hot-loader (10 pure-ASM IPU hooks, 10,614 B exact 5,658-span skeleton guard, 714,372 FP16 checks, 64-bit NC DRAM readback, and `0x94F0` `FKB3 v2` telemetry). Live-verified on physical Z5II in 30 Hz LiveView with zero menu/reboot steps: **`142–169 ms`** IPU gate (~0.5 s total including SD read & verification) for `V3.3C ↔ Stock Airplane` and `REQ='3'` arbitrary same-skeleton custom weights (V4/Kiger), automatic fail-closed ROM rollback on card eject or `SAFE.FLAG`, live-verified zero-write `SAFE` on pure Noop eject, and `furrykon_cli.py prepare-z5ii-sd` for offline PC-side validation and exFAT staging (both inserted cards must be exFAT or leave the second slot empty).
- [x] **FurryKON × FPW Studio**: Driver-free Windows WPD/MTP LiveView, zero-click auto-connect / in-UI multi-camera switcher, zero-scroll 2-tab workspace, click-to-focus, and AF trajectory telemetry workstation (FPW UIKIT（作者：折纸千野）). Recording supports byte-level deduplication of consecutive frames, three storage modes (`WebP Dedup` / `Event Smart` / `Raw Dedup`), synchronous ordered JSONL logging, and dual-worker fast WebP encoding (verified 0-drop at 65+ fps on live Z5II).
- [x] **Tier 0 + Tier 1 Clean-Room Release & Regression Suite**: Unified deterministic local assembler (`furrykon_cli.py`, including `build-model --weights` / `--weights-sha256` external weight-pack support, `probe-expeed7` read-only cross-body prober, and strict 5,681-command skeleton locking), dual-mode (`python` / `python -O`) clean-room regression suite, and end-to-end AI Agent guide (`AGENT_MERGE_GUIDE.md`).

### Known Open Issues & Active Research
- [ ] **Multi-Body Expansion** · [Z6III C 2.01 and Z50II C 1.11 seed testing](docs/04_z6iii_z50ii_seed_testing_guide.md). A community Z6III `C 2.01` sanitized `probe_report.json` has confirmed exact `5,681`-command `PCNNP 754` and `RANK754` matches (plus live pure-RAM `M6GA` feasibility; future Z6III integration will prioritize RAM plugin compatibility); Z50II `C 1.11` dual-read seed reports are still open.
- [ ] **Multi-Fursuit Group Selection & Distant Small-Eye Frame Stability ([Issue #3](https://github.com/ye602a/FurryKON/issues/3) Live Convergence)** — *Native AF-Mode Solution Verified; Auto-Area Sticky Patch Archived Offline; Shifting to V4 Data*
  - `v1.1.0` (`BH-02d`) under `AF-C` handles single-head L/R eye ping-pong reliably; in 3–5+ equal-size group shots, pure Auto-Area AF cannot infer photographer intent and small-eye / slightly defocused frames can trigger jumps to neighboring heads.
  - **Live & Offline Replay Findings**: Physical Z5II tests confirmed that Nikon's native **3D-Tracking + `Furry` Subject Detection** (or Wide-Area AF `S/C1`, or directional-pad subject lock in Auto-Area) reliably locks onto the chosen fursuiter with zero firmware risk. Offline replay on full 65+ fps multi-fursuit traces also showed that an Auto-Area two-head sticky patch (Stage 2E) delivers minimal benefit in 3+ subject crowds while risking pan-handoff lag if widened; Stage 2E is therefore **archived as offline research (not slated for flashing)**, and Auto-Area small-eye stability shifts to **V4 training via [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)**.
- [ ] **Recessed Eye-Mesh Front-Focus onto Nose / Eye-Rim / Cheek (EXPEED 7 PDAF Cell Selection · [Issue #5](https://github.com/ye602a/FurryKON/issues/5))** — *Root Cause Mapped, Pending Contrast RAWs & Controlled Ablation*
  - **Symptom**: On deep-recessed fursuit eyes, Single-Point AF hits the eye mesh reliably, whereas Wide-area AF or Subject Detection can consistently bias focus onto the closer nose tip, eye rim, or cheek.
  - **Empirical & Community Cross-Verification**: Offline disassembly and public EXPEED 7 AF research ([Tony-Liu217/Nikon-Z8-Expeed7-AF-Research-and-Optimization](https://github.com/Tony-Liu217/Nikon-Z8-Expeed7-AF-Research-and-Optimization), [KFusen/expeed7-NeuralAEAF](https://github.com/KFusen/expeed7-NeuralAEAF)) converge on the same underlying behavior — display eye boxes and actual PDAF eye slots follow separate pipelines, and narrow eye boxes (`≤4` spanned columns) pull in overlapping horizontal strips and fall into **unweighted minimum (closest-cell) selection**, alongside head-eye delta fallback and vertical eye-height gates. Naive fixed-percentage box shrinking or forcing a single cell backfires (triggering outlier min-cell capture, eye-height skipping, or background misses).
  - **Planned Path**: Confirm active paths on contrast NEF RAWs, then run a 2×2 ablation combining **tighter V4 visible-eye-mesh labeling (trimming rim/fur)** with a clean-room **eye-center distance-weighted multi-cell fusion** scoped strictly to valid `Furry` eye detections.

### Mid-to-Long-Term Research Tracks (Updated After Empirical Audits & Ablations)
1. **Dual-Engine Offline Toolchains (PCNNP + NeuPro-S)** — *Core Offline Infrastructure Built*
   - **Bit-Exact PCNNP `754` FP16 Emulator + BA2 `Design B` Verifier (Gate A)**: Implements verified EXPEED 7 IPU arithmetic (`u8/256`, 16-lane RTZ/FTZ balanced tree reduction) coupled with BA2 Top-32 decoding, 0-bit verified against public physical `744` fixtures, with full 800-frame real-trace replay and reusable `--weights` external pack diagnosis (same-input Z5II `754` hardware output capture still pending).
   - **NeuPro-S `QDATA` Codec, INT16 Forward & `pcs + extra <= 16` Auditor**: Byte-exact 31-layer tiled weight encode/decode roundtrip, 35-layer INT16 forward alignment, and `pcs + extra <= 16` effective-shift checks.
2. **Mainline Focus: Fursuit Core Iteration (V3.5/V4) & Satellite Weight-Pack Ecosystem** — *Top Practical Priority*
   - **Keep Dedicated `754` (`Furry`) as the Full-FPS Mainline**: Full 800-frame offline replay showed that most camera no-box frames already have strong `V3.3C + valopt_g25_35` head/eye responses and lowering to `g20_30` adds zero no-box recovery; next iterations will separate weak distant/clipped-head data gaps from live ISP/ROI/Host tracking gaps rather than blindly lowering thresholds.
   - **Core & Companion Packs**: Preserve the proven `Z5II Stage 2D BH-02d` firmware baseline while pursuing strict bucketed A/B ablations for **Kig-style fursuit heads** alongside Kemono & Western heads with zero regression. Non-fursuit verticals (e.g. a dedicated **animegao kigurumi / kiger** model) stay strictly separated from FurryKON's mainline and ship as lightweight **weights-only companion repositories** reusing `furrykon_cli.py --weights` and `FurryKON × FPW Studio`.
   - **Upstream Open Data Infrastructure ([OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data))**: Data expansion and bucket-ratio ablations for `V3.5 / V4 / V5` (covering distant convention cold-start, real motion blur, clipped heads, Kig & realistic fursuits) will build on the independent, brand-agnostic upstream project **[OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)** (MIT License) — providing unified `Body / Head / Eye` SOPs, 10-category hard negatives, an AI-Agent-friendly privacy scrubbing CLI + Chinese `ofaf studio` workbench, and strict non-generative / zero-raw-photos-on-GitHub / revocable consent guardrails. `FurryKON` consumes compliant batches strictly one-way and continues gating every release on its own independent locked test set.
   - Community-contributed icon packs and multi-firmware port profiles (requires per-firmware clean-room verification).
3. **Auto-Mode Multi-Subject Research** — *Three Shortcuts Empirically Retired & Archived*
   - *Disproven shortcuts retired*: (1) Naive `Auto` scheduler mask injection collides with stock `NP VEH` shared request/state slots and does not inherit `mode=6` enhancements; (2) stock `NP2K` has no usable "free 3rd model slot" (Resource 3 length is `0`, entry `0x17` is a NOP); (3) partial/frozen-backbone fine-tuning of `QDATA_VEH` hit a **shared-objectness structural wall** in real INT16 ablations — keeping objectness suppressed yields `0` real-frame head/eye hits, while lifting objectness causes widespread stock vehicle false triggers and a seesaw drop in fursuit class probability.
   - Re-opening `Auto` mode would require full-network multi-vehicle + fursuit joint retraining (plus `QDATA_ANI` coordination); dedicated `Furry` (`754` + `Stage 2D BH-02d`) remains the global optimum.
4. **[Track 4 · Dual EXPEED 6 experimental research preview for Z7 II / Z6 II](experimental/dual_expeed6/)**
   - Color `B2-PureFix+V32` and grayscale `G4+V32` targeting native Z7 II `384×256 Y8` shortlist four heads, verify and refine the boxes, then search the winner for eyes. Both integer cascades matched the frozen ARMv7-A `SMLAD` results layer by layer across seven frames with a 0-bit difference.
   - Neither camera has been tested physically. Gather more characters, sessions and empty scenes through [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) for separate acquisition and retention calibration. Work with owners to verify native inputs, secondary E6 dual-core timing, three sensitivity settings and closed-loop stock AF-C focus.
5. **Z5II General Plugin Base & Single-Base Coexistence ([Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II))** — *`v0.3.0` 9U `M4` Single-Base Live-Verified; `M5-A` 12U Stage 1 Live-Verified*
   - **Why cross-linked & boundary**: While seeking a clean, revertable card-boot base for Z5II, the author spun off the subject-agnostic `Fenestra v1.0` runtime into **[Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II)** (`PolyForm-Noncommercial-1.0.0`, kept strictly separate from FurryKON's `CC BY-NC-SA 4.0` for all Z5II photographers).
   - **Live verification status**: `Konestra-Z5II v0.3.0` is live-verified on physical Z5II `C 1.20` with **9-unit `M4` single-base coexistence (`52/52 PASS`)**, running portable Fenestra `.wlm` plugins alongside 1.54 MB same-skeleton `754` live hot-swap, Safe Format, and hot-eject ROM rollback, plus a `+203 KiB Pool 0` pure-SD diet and CJK native menu fix. **12-unit `M5-A`** has also passed physical Stage 1 6-step `BA2` safe cold-reload testing, with Stage 2 full overlay and `.ZSP` single-card multi-subject switching next.
6. **Long-Term PCNNP Compiler Extensions & `48×32` Head Research (Gate B → C → D)** — *Paused Pending Hardware Fixtures*
   - Offline audits verified the `8xxx` upsampling structure and 4 same-selector lane-mixing skip primitives in `1104`/`710`/`1100`, alongside three stock `754` BA2 hard limits (`0x1A000` > signed 16-bit `addi`, `Object` overflow past `+320`, and 18-curve Rank-Table colliding with gates at `01F89F44`).
   - Because `8xxx` phase ordering and post-processing remain ambiguous without physical hardware output fixtures, Gate B is paused under evidence discipline until physical fixtures are available.
