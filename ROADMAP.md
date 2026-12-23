# FurryKON 演进路线图 / Roadmap

> **v1.1.0 当前实机黄金基线**：Nikon Z5II (`C 1.20`) `z5ii-full`（V3.3 Group C + `valopt_g25_35` + Stage 2A + Stage 2B Design B Top-32 & 动态 ROI + Stage 2D `BH-02d` 双眼防跳与原生 `< >` 切眼）。`v1.0.5` 已开放跨机型 `build-model` 离线组装与多机型 `FurryKON × FPW Studio` WPD 直连；Z8 C 3.11 等其他机身实机加载仍需另行验证的兼容运行时。

---

## 简体中文路线图

### 已通关里程碑（Nikon Z5II `C 1.20` 实机验证）
- [x] **V3.3 Group C + Design B 低 Gate 曲线**：基于尼康真实 129 点非线性 AF Gamma LUT 与半头裁边训练；零重训标定 `valopt_g25_35` / `valopt_g20_30`。
- [x] **Stage 2A**：模式 6 隔离 `extent=2`（原厂 `750` 车辆 0 回归）+ 方案 `A+` 左右眼空间连续性防跳锁。
- [x] **Stage 2B-1（IPU BA2 Design B）**：在 512 KiB BA2 控制固件内为 Job `754` 专属升级全图全局 Top-32，打破原厂 32 槽先到先得截断。
- [x] **Stage 2B-2（原生硬件动态 ROI）**：模式 6 隔离启用 `1.5× / 1.8×` 硬件动态放大，实现 24mm 广角极远 `7×7 ~ 9×7 px` 芝麻眼稳锁。
- [x] **Stage 2C（`BH-02c`，全面超越 744 嫁接方案）**：零 UI 改动实现取景器原生 `< >` 切眼箭头、多重选择器/摇杆/宽区域 `Fn` 切眼、主眼 `Role 1` 自动同步、上游 3 帧抗闪回与 `OK` 键联动取消。
- [x] **Stage 2D（`BH-02d`）** 结合双眼中点、头部中心 `+2A0` 和头宽 `+298` 消除单眼闪烁引起的高频来回跳眼。`z5ii-full` 默认启用，旧版保留为 `z5ii-bh02c`。
- [x] **FurryKON × FPW Studio**：免换驱动 Windows 原生 WebView2 实时取景、单机自动直连/多机一键切换、零滚动双标签工作区、点击对焦与 AF 遥测轨迹录制工作站（FPW UIKIT（作者：折纸千野））。录制支持连续帧字节级去重和三档存储（`WebP Dedup` / `Event Smart` / `Raw Dedup`）。
- [x] **Tier 0 + Tier 1 洁净室发布与防回归底座**：跨平台本地确定性组装 CLI（`furrykon_cli.py`，支持 `build-model --weights` / `--weights-sha256` 独立权重包挂载与 5,681 指令骨架强门禁）、全仓 80 项双模式（`python` / `python -O`）防回归单测与中文主版冷启动落地协议（`AGENT_MERGE_GUIDE.md`）。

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
5. **「远期 PCNNP 编译器扩展与 `48×32` 高密头研究（Gate B → C → D）」** — *按证据纪律暂停待物理夹具*
   - 离线审计已核验 `1104`/`710`/`1100` 的 `8xxx` 扩展结构与 4 处同 selector 混装 lane 跳连原语；同时也已实锤在现有 `754` BA2 解码器上直接追加 `48×32` 第三头会撞上输出区长度超 16 位立即数、`Object` 工作区越界覆盖 `+320` 与 18 条 Rank 曲线撞 Gate 三道硬墙。
   - 因 `8xxx` 相位排列与后处理细节在无真机物理输出夹具时存在多解，Gate B 当前按证据纪律暂停，待后续取得物理夹具后再重启 Gate B → C → D 阶梯验证。

---

## English Roadmap

> **v1.1.0 live-verified baseline** on Nikon Z5II C 1.20 is `z5ii-full` with V3.3C, `valopt_g25_35`, Stage 2A, Stage 2B (Top-32 and Dynamic ROI) and Stage 2D `BH-02d`.

### Completed Milestones (Live-Verified on Nikon Z5II `C 1.20`)
- [x] **V3.3 Group C + Design B Low-Gate Curves**: Trained against Nikon's real 129-point nonlinear AF Gamma LUT & partial-head crops; zero-retrain `valopt_g25_35` / `valopt_g20_30` calibration.
- [x] **Stage 2A**: Mode-6-isolated `extent=2` (0 regression on stock `750` Vehicle) + `A+` spatial L/R eye continuity lock.
- [x] **Stage 2B-1 (IPU BA2 Design B)**: 100% Job-754-isolated Global Rank Top-32 inside the 512 KiB IPU BA2 control firmware.
- [x] **Stage 2B-2 (Native Dynamic ROI)**: Mode-6-isolated `1.5× / 1.8×` hardware Dynamic ROI zoom for ultra-distant tiny eyes (`7×7 px`).
- [x] **Stage 2C (`BH-02c`, Supersedes 744 Grafting)**: Zero-UI-edit native EVF/LCD `< >` eye-switching arrows, durable multi-selector/joystick/Wide-Fn switching, unified `Role 1` promotion, upstream 3-frame anti-flicker guard, calm `1.8× / 400 ms` auto arbiter, and native `OK` cancel sync.
- [x] **Stage 2D (`BH-02d`)** uses the paired-eye midpoint, head center (`+2A0`) and width (`+298`) to eliminate rapid eye switching caused by single-eye flicker. `z5ii-bh02c` retains the previous behavior.
- [x] **FurryKON × FPW Studio**: Driver-free Windows WPD/MTP LiveView, zero-click auto-connect / in-UI multi-camera switcher, zero-scroll 2-tab workspace, click-to-focus, and AF trajectory telemetry workstation (FPW UIKIT（作者：折纸千野）). Recording supports byte-level deduplication of consecutive frames and three storage modes (`WebP Dedup` / `Event Smart` / `Raw Dedup`).
- [x] **Tier 0 + Tier 1 Clean-Room Release & Regression Suite**: Unified deterministic local assembler (`furrykon_cli.py`, including `build-model --weights` / `--weights-sha256` external weight-pack support with strict 5,681-command skeleton locking), 80-test dual-mode (`python` / `python -O`) clean-room regression suite, and end-to-end AI Agent guide (`AGENT_MERGE_GUIDE.md`).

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
5. **Long-Term PCNNP Compiler Extensions & `48×32` Head Research (Gate B → C → D)** — *Paused Pending Hardware Fixtures*
   - Offline audits verified the `8xxx` upsampling structure and 4 same-selector lane-mixing skip primitives in `1104`/`710`/`1100`, alongside three stock `754` BA2 hard limits (`0x1A000` > signed 16-bit `addi`, `Object` overflow past `+320`, and 18-curve Rank-Table colliding with gates at `01F89F44`).
   - Because `8xxx` phase ordering and post-processing remain ambiguous without physical hardware output fixtures, Gate B is paused under evidence discipline until physical fixtures are available.
