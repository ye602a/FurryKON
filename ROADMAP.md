# FurryKON 演进路线图 / Roadmap

> **当前实机黄金基线**：Nikon Z5II (`C 1.20`) `z5ii-full`（V3.3 Group C + `valopt_g25_35` + Stage 2A + Stage 2B Design B Top-32 & 动态 ROI + Stage 2C `BH-02c` 原生 `< >` 切眼）。`v1.0.5` 已开放跨机型 `build-model` 离线组装与多机型 `FurryKON × FPW Studio` WPD 直连；Z8 C 3.11 等其他机身实机加载仍需另行验证的兼容运行时。

---

## 简体中文路线图

### 已通关里程碑（Nikon Z5II `C 1.20` 实机验证）
- [x] **V3.3 Group C + Design B 低 Gate 曲线**：基于尼康真实 129 点非线性 AF Gamma LUT 与半头裁边训练；零重训标定 `valopt_g25_35` / `valopt_g20_30`。
- [x] **Stage 2A**：模式 6 隔离 `extent=2`（原厂 `750` 车辆 0 回归）+ 方案 `A+` 左右眼空间连续性防跳锁。
- [x] **Stage 2B-1（IPU BA2 Design B）**：在 512 KiB BA2 控制固件内为 Job `754` 专属升级全图全局 Top-32，打破原厂 32 槽先到先得截断。
- [x] **Stage 2B-2（原生硬件动态 ROI）**：模式 6 隔离启用 `1.5× / 1.8×` 硬件动态放大，实现 24mm 广角极远 `7×7 ~ 9×7 px` 芝麻眼稳锁。
- [x] **Stage 2C（`BH-02c`，全面超越 744 嫁接方案）**：零 UI 改动实现取景器原生 `< >` 切眼箭头、多重选择器/摇杆/宽区域 `Fn` 切眼、主眼 `Role 1` 自动同步、上游 3 帧抗闪回与 `OK` 键联动取消。
- [x] **FurryKON × FPW Studio**：免换驱动 Windows 原生 WebView2 实时取景、点击对焦与 AF 遥测轨迹录制工作站（FPW UIKIT（作者：折纸千野））。
- [x] **Tier 0 + Tier 1 洁净室发布与防回归底座**：跨平台本地确定性组装 CLI（`furrykon_cli.py`，支持 `build-model --weights` / `--weights-sha256` 独立权重包挂载与 5,681 指令骨架强门禁）、全仓 52 项双模式（`python` / `python -O`）防回归单测与中文主版冷启动落地协议（`AGENT_MERGE_GUIDE.md`）。

### 中长期技术演进方向（按 2026-12-22 实证审计更新）
1. **「双引擎底层离线工具链（PCNNP + NeuPro-S）」** — *当前底层基建重心*
   - **PCNNP `754` 逐比特 FP16 CPU 仿真器 + BA2 `Design B` 联合验证链（Gate A）**：基于 EXPEED 7 IPU 实证算术规则（`u8/256` 输入、16-lane RTZ/FTZ 平衡归约树），离线复现 `24×16 / 12×8` 输出与 BA2 Top-32 候选流（同源 `744` 正文已通过公开物理夹具 0-bit 对齐；Z5II `754` 已完成软件回归，同输入硬件输出夹具仍待补充），服务于兽装与垂直权重包的免刷机离线校准。
   - **NeuPro-S `QDATA` 离线编解码与 `pcs + extra <= 16` 防回绕校验器**：实现 `QDATA_VEH` / `QDATA_ANI` 全 31 层分块权重编解码 0 字节差往返校验，以及有效移位 `pcs + extra <= 16` 门禁与负端裁剪越界风险告警（移位合规不单独保证零回绕）。
2. **「Auto 自动主体模式多目标兼容（真人 + 动物 + 车辆 + 兽装）」** — *已纠偏换轨*
   - *已实证排除的旧路径*：直接改 `Auto` 调度掩码追加 IPU `754` 会与原厂 `NP VEH` 共享请求/状态槽且不继承 `mode=6` 增强；原厂 `NP2K` 亦不存在可直接启用的“空闲第 3 模型槽”（资源 3 长度为 0、功能表 `0x17` 为空操作）。
   - **新探索方向（不动可执行代码与调度器，仅离线评估模型权重替换）**：利用 `QDATA_VEH` 原生飞机/头部/眼部类槽位（Raw `6/7` → Host `8/12`，结合 Raw `3` 机身父框对照；Raw `5` 飞机专属尚未独立证实）探索离线微调承载兽装（同时保持车辆召回不退化），并配合 `QDATA_ANI` 负样本抑制兽装误判为动物/鸟类（防止 `Animal > Vehicle` 优先级劫持）；替换权重仍会修改模型数据，且实时帧率、带宽与跨模式零回归须在离线与后续实机逐项验证。日常精拍主力仍保持专属 `Furry`（`754` + `Stage 2C BH-02c`）。
3. **「远期 PCNNP 编译器扩展与广角冷启动架构探索（Gate B → C → D）」**
   - 离线审计已实锤 `1104`/`710`/`1100` 的 `8xxx` 可学习 2× 上采样与同 selector 混装 lane 跳连原语；同时亦实锤在现有 `754` BA2 解码器上直接追加 `48×32` 第三头会撞上输出区长度超 16 位立即数、`Object` 工作区越界覆盖 `+320` 与 18 条 Rank 曲线撞 Gate 三道硬墙。
   - 因此不再尝试“单靠扩 NOR 强塞第三头”，而是严格按 **Gate A（`754` 硬件夹具闭合）→ Gate B（`8xxx` 算术语义闭合）→ Gate C/D（流式 BA2/尺度重分配完整闭环）** 阶梯推进，未闭合前停在离线研究阶段。
4. **「模型持续迭代、兽装全品类拓展与独立权重扩展包生态」**
   - **FurryKON 兽装主线**：坚守已实机通关的 `Z5II Stage 2C BH-02c` 稳态固件底座，结合真实广角实拍轨迹数据探索下一代广角冷启动模型（V3.5 / V4）与 `valopt_g20_30` 组合优化；通过严格分桶 A/B 消融实验评估在零退步前提下将 **K系兽头（Kig 兽装）** 融入主线（日系 + 欧美 + K系）；探索短时遮挡追踪续锁等后处理增强。
   - **独立权重扩展包（Satellite Model Pack）架构**：将本仓库底层工具链（`furrykon_cli.py --weights` + `FurryKON × FPW Studio`）打造为可复用的 EXPEED 7 自定义对焦底座；非兽装垂直主体（例如**二次元人形头壳 / kiger 专用模型**）**不混入 FurryKON 兽装主线**，而是以「纯权重轻量独立项目」形式单独训练与发布，零代码重复、直接复用本仓库 CLI 完成本地洁净装配与独立 SHA-256 完整性校验。
   - 开放社区自定义图标包与多版本/多机型洁净室移植 Profile（均需独立完成每版本硬件验证与哈希核对）。

---

## English Roadmap

### Completed Milestones (Live-Verified on Nikon Z5II `C 1.20`)
- [x] **V3.3 Group C + Design B Low-Gate Curves**: Trained against Nikon's real 129-point nonlinear AF Gamma LUT & partial-head crops; zero-retrain `valopt_g25_35` / `valopt_g20_30` calibration.
- [x] **Stage 2A**: Mode-6-isolated `extent=2` (0 regression on stock `750` Vehicle) + `A+` spatial L/R eye continuity lock.
- [x] **Stage 2B-1 (IPU BA2 Design B)**: 100% Job-754-isolated Global Rank Top-32 inside the 512 KiB IPU BA2 control firmware.
- [x] **Stage 2B-2 (Native Dynamic ROI)**: Mode-6-isolated `1.5× / 1.8×` hardware Dynamic ROI zoom for ultra-distant tiny eyes (`7×7 px`).
- [x] **Stage 2C (`BH-02c`, Supersedes 744 Grafting)**: Zero-UI-edit native EVF/LCD `< >` eye-switching arrows, durable multi-selector/joystick/Wide-Fn switching, unified `Role 1` promotion, upstream 3-frame anti-flicker guard, calm `1.8× / 400 ms` auto arbiter, and native `OK` cancel sync.
- [x] **FurryKON × FPW Studio**: Driver-free Windows WPD/MTP LiveView, click-to-focus, and AF trajectory telemetry workstation (FPW UIKIT（作者：折纸千野）).
- [x] **Tier 0 + Tier 1 Clean-Room Release & Regression Suite**: Unified deterministic local assembler (`furrykon_cli.py`, including `build-model --weights` / `--weights-sha256` external weight-pack support with strict 5,681-command skeleton locking), 52-test dual-mode (`python` / `python -O`) clean-room regression suite, and end-to-end AI Agent guide (`AGENT_MERGE_GUIDE.md`).

### Mid-to-Long-Term Research Tracks (Updated 2026-12-22 After Hardware Audit)
1. **Dual-Engine Offline Toolchains (PCNNP + NeuPro-S)** — *Current Core Infrastructure Focus*
   - **Bit-Exact PCNNP `754` FP16 CPU Emulator + BA2 `Design B` Joint Verifier (Gate A)**: Implement the verified EXPEED 7 IPU arithmetic profile (`u8/256`, 16-lane RTZ/FTZ balanced tree reduction) coupled with BA2 Top-32 decoding (0-bit verified against public physical `744` fixtures; Z5II `754` software regression passed, same-input Z5II `754` hardware output capture still pending) for offline calibration before touching hardware.
   - **NeuPro-S `QDATA` Codec & `pcs + extra <= 16` Wrap-Around Auditor**: Byte-exact 31-layer tiled weight encode/decode roundtrip verification plus `pcs + extra <= 16` effective-shift checks and negative-clip endpoint risk warnings (shift compliance alone does not guarantee zero wrap-around).
2. **Auto-Mode Multi-Subject Support (People + Animal + Vehicle + Fursuit)** — *Re-Routed After Audit*
   - *Disproven shortcuts retired*: Naive `Auto` scheduler mask injection collides with stock `NP VEH` shared request/state slots and does not inherit `mode=6` enhancements; stock `NP2K` also has no usable "free 3rd model slot" (Resource 3 has length `0` and table entry `0x17` is a NOP).
   - **Executable-code-free offline research path**: Explore fine-tuning `QDATA_VEH`'s native airplane/head/eye class slots (Raw `6/7` → Host `8/12`, alongside Raw `3` body contrast; Raw `5` airplane exclusivity remains unproven) for fursuit detection while preserving vehicle recall, paired with `QDATA_ANI` negative suppression to prevent `Animal > Vehicle` priority hijacking. Replacing weights still modifies firmware data, and zero latency/regression impact remains subject to offline and hardware validation. Dedicated `Furry` mode (`754` + `Stage 2C BH-02c`) remains the primary high-precision baseline.
3. **Long-Term PCNNP Compiler Extensions & Wide-Angle Architecture (Gate B → C → D)**
   - Offline audits verified the `8xxx` learnable 2× upsampling and same-selector lane-mixing skip primitives in `1104`/`710`/`1100`, but also exposed three hard BA2 walls against naively appending a `48×32` 3rd head to stock `754` (output size `0x1A000` exceeding signed 16-bit `addi`, `Object` buffer overflow past `+320`, and 18-curve Rank-Table colliding with gates at `01F89F44`).
   - Progress strictly through offline **Gate A → B → C → D** milestones before considering any firmware deployment.
4. **Fursuit Core Iteration & Satellite Weight-Pack Ecosystem**
   - **FurryKON Fursuit Core**: Keep the proven `Z5II Stage 2C BH-02c` firmware baseline untouched while pursuing wide-angle landscape cold-start training data (V3.5/V4), `valopt_g20_30`, strict bucketed A/B ablations for **Kig-style fursuit heads** alongside Kemono & Western heads with zero regression, and short-term occlusion hold.
   - **Satellite Model-Pack Architecture**: Evolve FurryKON's clean-room CLI (`furrykon_cli.py --weights`) and `FurryKON × FPW Studio` into a reusable EXPEED 7 custom-AF base. Non-fursuit verticals (e.g. a dedicated **animegao kigurumi / kiger** model) stay strictly separated from FurryKON's fursuit mainline and are trained/published as lightweight **weights-only companion repositories** with independent SHA-256 integrity verification.
   - Community-contributed icon packs and multi-firmware port profiles (requires per-firmware clean-room verification).
