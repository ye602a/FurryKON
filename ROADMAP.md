# FurryKON 演进路线图 / Roadmap

> **当前实机黄金基线**：Nikon Z5II (`C 1.20`) `z5ii-full`（V3.3 Group C + `valopt_g25_35` + Stage 2A + Stage 2B Design B Top-32 & 动态 ROI + Stage 2C `BH-02c` 原生 `< >` 切眼）。`v1.0.5` 已开放跨机型 `build-model` 离线组装与多机型 WPD Studio 直连；Z8 C 3.11 等其他机身实机加载仍需另行验证的兼容运行时。

---

## 简体中文路线图

### 已通关里程碑（Nikon Z5II `C 1.20` 实机验证）
- [x] **V3.3 Group C + Design B 低 Gate 曲线**：基于尼康真实 129 点非线性 AF Gamma LUT 与半头裁边训练；零重训标定 `valopt_g25_35` / `valopt_g20_30`。
- [x] **Stage 2A**：模式 6 隔离 `extent=2`（原厂 `750` 车辆 0 回归）+ 方案 `A+` 左右眼空间连续性防跳锁。
- [x] **Stage 2B-1（IPU BA2 Design B）**：在 512 KiB BA2 控制固件内为 Job `754` 专属升级全图全局 Top-32，打破原厂 32 槽先到先得截断。
- [x] **Stage 2B-2（原生硬件动态 ROI）**：模式 6 隔离启用 `1.5× / 1.8×` 硬件动态放大，实现 24mm 广角极远 `7×7 ~ 9×7 px` 芝麻眼稳锁。
- [x] **Stage 2C（`BH-02c`，全面超越 744 嫁接方案）**：零 UI 改动实现取景器原生 `< >` 切眼箭头、多重选择器/摇杆/宽区域 `Fn` 切眼、主眼 `Role 1` 自动同步、上游 3 帧抗闪回与 `OK` 键联动取消。
- [x] **FurryKON × FPW Studio**：免换驱动 Windows 原生 WebView2 实时取景、点击对焦与 AF 遥测轨迹录制工作站（FPW UIKIT 作者：**折纸千野**）。
- [x] **Tier 0 + Tier 1 洁净室发布与冷启动 Agent 协议**：跨平台本地确定性组装 CLI（`furrykon_cli.py`）与中文主版冷启动落地协议（`AGENT_MERGE_GUIDE.md`）。

### 中长期技术演进方向
1. **「Auto 自动主体模式通吃（真人 + 动物 + 兽装同时识别）」** — *实用优先级最高*
   - **Step 1（轻量探路）**：逆向 `Auto` 主体调度器，评估轻量接入现役 IPU `754` 的低风险可行性。
   - **Step 2（双 NPU 零损耗并发）**：编写 CEVA NeuPro（`NP2K` `QDATA_ANI` / `QDATA_VEH` 及空闲 1.5 MiB 第 3 槽）离线解包与 INT16 前向对齐脚本，探索 `IPU + NeuPro` 真正零帧率折损的并发 `Auto` 模式。
2. **「自研 PCNNP 编译器 + FPN `48×32` 高密度兽眼头」** — *架构上限最高*
   - 利用 IPU 原生 `8xxx` 可学习 2× 上采样与 U-Net Concat 原语（见原厂 `1104`/`710`），将特征网格密度从 `24×16` 翻倍至 `48×32`（4× 锚框密度），并利用 NOR 富余空间突破 1.54 MB 约束，专项攻克**广角 `1.0×` 冷启动小头/小眼**的最后一块短板。
3. **「模型持续迭代、兽装全品类拓展与独立权重扩展包生态」**
   - **FurryKON 兽装主线**：结合真实广角实拍轨迹数据探索下一代广角冷启动模型（V3.5 / V4）与 `valopt_g20_30` 组合优化；通过 A/B 消融实验评估在零退步前提下将 **K系兽头（Kig 兽装）** 融入主线（日系 + 欧美 + K系）；探索机身潜伏功能（如 `XM6_CV` 极端遮挡短时追踪续锁等）。
   - **独立权重扩展包（Satellite Model Pack）架构**：将本仓库底层工具链（`furrykon_cli.py` + `FurryKON × FPW Studio`）逐步演进为可复用的 EXPEED 7 自定义对焦底座；非兽装垂直主体（例如**二次元人形头壳 / kiger 专用模型**）**不混入 FurryKON 兽装主线**，而是以「纯权重轻量独立项目」形式单独训练与发布，零代码重复、直接复用本仓库 CLI 完成本地洁净装配与验签。
   - 开放社区自定义图标包与多版本/多机型洁净室移植 Profile（均需独立完成每版本硬件验证与哈希核对）。

---

## English Roadmap

### Completed Milestones (Live-Verified on Nikon Z5II `C 1.20`)
- [x] **V3.3 Group C + Design B Low-Gate Curves**: Trained against Nikon's real 129-point nonlinear AF Gamma LUT & partial-head crops; zero-retrain `valopt_g25_35` / `valopt_g20_30` calibration.
- [x] **Stage 2A**: Mode-6-isolated `extent=2` (0 regression on stock `750` Vehicle) + `A+` spatial L/R eye continuity lock.
- [x] **Stage 2B-1 (IPU BA2 Design B)**: 100% Job-754-isolated Global Rank Top-32 inside the 512 KiB IPU BA2 control firmware.
- [x] **Stage 2B-2 (Native Dynamic ROI)**: Mode-6-isolated `1.5× / 1.8×` hardware Dynamic ROI zoom for ultra-distant tiny eyes (`7×7 px`).
- [x] **Stage 2C (`BH-02c`, Supersedes 744 Grafting)**: Zero-UI-edit native EVF/LCD `< >` eye-switching arrows, durable multi-selector/joystick/Wide-Fn switching, unified `Role 1` promotion, upstream 3-frame anti-flicker guard, calm `1.8× / 400 ms` auto arbiter, and native `OK` cancel sync.
- [x] **FurryKON × FPW Studio**: Driver-free Windows WPD/MTP LiveView, click-to-focus, and AF trajectory telemetry workstation (FPW UIKIT by **折纸千野**).
- [x] **Tier 0 + Tier 1 Clean-Room Release & Cold-Start Agent Protocol**: Unified deterministic local assembler (`furrykon_cli.py`) & end-to-end AI Agent guide (`AGENT_MERGE_GUIDE.md`).

### Mid-to-Long-Term Research Tracks
1. **Auto-Mode Unified Subject Detection (People + Animal + Fursuit Simultaneously)** — *Highest Practical Priority*
   - Step 1: Audit the `Auto` subject-detection scheduler for a lightweight path incorporating existing IPU `754`.
   - Step 2: Offline unpacking and INT16 forward alignment for CEVA NeuPro (`NP2K` `QDATA_ANI` / `QDATA_VEH` and unused 1.5 MiB slot 3) to enable true zero-latency dual-NPU (`IPU + NeuPro`) concurrent `Auto` detection.
2. **Custom PCNNP Compiler + FPN `48×32` High-Density Eye Head** — *Highest Architectural Ceiling*
   - Leverage IPU's native `8xxx` learnable 2× upsampling and U-Net Concat primitives (observed in stock `1104`/`710`) to double spatial grid resolution (`24×16 → 48×32`, 4× anchor density), specifically targeting wide-angle `1.0×` cold-start recall on tiny fursuit heads.
3. **Fursuit Core Iteration & Satellite Weight-Pack Ecosystem**
   - **FurryKON Fursuit Core**: Evaluate wider-angle landscape cold-start training data (V3.5/V4) alongside `valopt_g20_30`, run A/B ablations for absorbing **Kig-style fursuit heads** alongside Kemono & Western heads with zero regression, and explore short-term occlusion tracking (`XM6_CV`).
   - **Satellite Model-Pack Architecture**: Evolve FurryKON's clean-room CLI (`furrykon_cli.py`) and `FurryKON × FPW Studio` into a reusable EXPEED 7 custom-AF base. Non-fursuit verticals (e.g. a dedicated **animegao kigurumi / kiger** model) stay strictly separated from FurryKON's fursuit mainline and are trained/published as lightweight **weights-only companion repositories** that reuse this repo's assembler and verification toolchain without code duplication.
   - Community-contributed icon packs and multi-firmware port profiles (requires per-firmware clean-room verification).
