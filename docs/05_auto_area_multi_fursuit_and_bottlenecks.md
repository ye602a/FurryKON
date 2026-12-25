# EXPEED 7 自动区域多兽装实证复盘、PDAF 合焦机理与当前四大瓶颈

> **100% Clean-Room Research Retrospective** · 2026-12-25 · 基于 Nikon Z5II (`C 1.20` · `FurryKON v1.1.0`) `12,706` 帧真实 `65–67 fps` `AF-C` 实拍轨迹与离线可控消融整理。本文不含任何厂商原始固件字节、原始指令表或未验证固件包。

---

## English Executive Summary

After shipping **`FurryKON v1.1.0`** (`BH-02d` Rev2, resolving single-fursuit L/R eye ping-pong on Nikon Z5II `C 1.20`), we conducted a full first-principles investigation of **Auto-Area AF multi-fursuit behavior**, **recessed eye-mesh PDAF focus bias**, and **cross-body portability** across **12,706 intact live `AF-C` frames (`65.7–67.3 fps`, 0 dropped frames)** spanning three real scenes (3-fursuit close-up + whip-pan, 4–5 equal-size couch portrait, and 20+ dense crowd):

1. **Practical Optimal Workflow (Live-Verified on Z5II `v1.1.0`)**:
   - **Solo / action tracking**: `AF-C` + **Auto-Area AF** + `Furry` (`BH-02d` holds eyes cleanly with 0 L/R ping-pong).
   - **Multi-fursuit group shots (3+ subjects)**: Switch to Nikon's native **`AF-C` + 3D-Tracking + `Furry`** (or Wide-Area AF `S/C1` / directional-pad subject lock in Auto-Area). Live testing confirmed 3D-Tracking locks cleanly onto the chosen fursuiter with zero firmware risk.
2. **Why We Explicitly Chose Restraint Over Auto-Area Sticky Firmware Patching**:
   - In high-confidence tiers (`rank >= 900`), native multi-subject ordering is governed primarily by **depth/ranging grid + framing geometry (center proximity & tiny box-width deltas)** rather than raw AI confidence ties — and stock **People** mode carries **no hidden multi-face stickiness table** that can simply be copied to the `754` slot (copying People's scale divisor actually makes switching *more* sensitive).
   - On all 12,706 frames, a first-principles offline controller combining **framing utility + Schmitt-trigger hysteresis + collective head-shift pan adaptation** reduced cross-head jumps by **`65.6%`** (`2,027 → 697`) with **`0` exit stale-hold** and **`1.10`-frame (~16 ms)** fast-pan handoff.
   - However, implementing persistent cross-frame arbitration inside Z5II firmware hits hard physical safety boundaries: the live-verified `BH-02d` 4 KiB working page has **`0 B` contiguous free space**, single-point upstream event cancellation cannot reliably distinguish manual subject selection from automatic switches, and partial clearing risks **tracker-vs-PDAF split-brain**. We therefore keep Z5II firmware conservatively anchored at the rock-solid **`v1.1.0`** and shift Auto-Area small-eye stability to **V4 data/model training** (note: in 4–5 fursuit couch shots, **same-head small-eye jitter was nearly 2× more frequent than true cross-head jumps**!).
3. **Four Transparent Bottlenecks Where the Community Can Directly Help**:
   - **(1) Cross-venue data for V4** ([OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) / QQ Group `1138899741`);
   - **(2) Firmware safety & memory boundaries** (welcoming EXPEED 7 RTOS / emulator contributors);
   - **(3) Paired `.NEF` RAWs for recessed eye-mesh PDAF bias** ([Issue #5](https://github.com/ye602a/FurryKON/issues/5));
   - **(4) Physical multi-body seed testing** for Z6III `C 2.01` & Z50II `C 1.11` ([Discussion #6](https://github.com/ye602a/FurryKON/discussions/6)) and Dual EXPEED 6 Z7 II / Z6 II ([Discussion #4](https://github.com/ye602a/FurryKON/discussions/4)).

---

## 一、12,706 帧 Z5II `v1.1.0` 真机 `AF-C` 实测全景

借助修复背压后的 `FurryKON × FPW Studio`（同步有序 JSONL + 双线程高速 WebP，实机连续 65–67 fps 0 丢帧），我们采集了 3 组完整 `AF-C` + 自动区域 + `Furry` 实录，覆盖从常规三人合照到 20+ 人极限群像：

| 实录场景 | 总帧数 / 帧率 | 画面特征 | `v1.1.0` 实机表现摘要 |
| :--- | :---: | :--- | :--- |
| **A. 3 兽头常规构图 + 快速甩镜** | `3,703` 帧 · `67.1 fps` | 正常漫展 3 人同框（眼宽 `18–24 px`），含大幅快速左右/上下甩镜 | 前 40 秒仅 2 次跳变（前 25 秒 0 跳、全程 0 固定格退化）；后 15 秒大幅甩镜出现运动模糊仍 100% 死跟同一只眼 |
| **B. 4–5 兽头等大沙发合照** | `5,883` 帧 · `67.3 fps` | 4–5 只等大等距兽头排排坐（远景小眼宽 `10–13 px`），对比纯自动态 vs 宿主选择保持态 | 纯自动态跳变率约 `6.1%`；进入原生选择保持态后暴跌近 **5 倍**（`1.3%`）。独立外观复核显示：纯自动态净跳中，**同头小眼抖动（54 次）几乎是真跨头跳（29 次）的 2 倍** |
| **C. 20+ 兽头极限大合照墙** | `3,120` 帧 · `65.7 fps` | 极高密度群像墙，测试多头极限识别与候选上限 | 拉近段（~10–12 兽头）锁定率达 **`99.7%`**（`671/673` 帧），525 次跳变中 `268` 次为远景多点固定格；并列高分头间存在 3 帧级跨头往返 |

### 实机验证得出的直接拍摄建议
- **单兽头 / 移动跟拍**：`AF-C` + **自动区域 AF** + `Furry`（`BH-02d` 已解决单眼闪烁引发的高频左右乒乓跳）。
- **多兽头同框合照（3 人及以上）**：强烈推荐切换至尼康原厂 **`AF-C` + 3D 跟踪 + `Furry`**（或宽区域 `S/C1`、自动区域拨方向键锁主）。实机验证在 4–5 人沙发合照下可直接实现稳定锁主、零副作用。

---

## 二、第一性原理深挖：为什么多人自动区域会跳？哪些路被实证证伪？

在决定是否继续给 Z5II 固件追加“自动区域多人防抢主补丁”之前，我们从控制论、多目标追踪文献与底层行为三个维度做了一轮完整探底，得出以下四个关键结论：

### 1. 原生高置信度档内并不靠“AI 分数微差”决胜，人像也没有隐藏的“留主表”
- 在密集实拍的跨头事件中，新选中兽头的检测分数高于与低于旧主几乎各占一半——进入最高置信度档（`rank >= 900`）后，原生自动区域多目标排序**不按检测分数细排，也不读取旧主身份**，而是依据**测距深度分桶 + 居中度 + 极细微的框宽/测距差**选优。
- 实证同时排除了“把飞机槽位参数照搬为人像参数即可自带多人黏性”的设想：人像模式同样不给旧主附加通用黏性加分；两者仅在物理尺度标定除数上不同，强行照搬人像除数反而会放大框宽波动敏感度、让换主更频繁；且不同主体类目的调度器、轨迹池与显示链路高度耦合，强行伪装类目会破坏原厂零回归底线。

### 2. 四条看似诱人的思路与实证结果对照

| 探索方向 | 12,706 帧离线实证 / 底层安全核验结果 | 最终工程裁决 |
| :--- | :--- | :---: |
| **A. 保守双头下游拦截（仅 2 个活动头生效）** | 3–20 人合照中 81% 的帧存在 `≥3` 个头，整体跨头跳仅微降 **`2.6%`**（近景段 `0%`）；若放宽强行保留，误留旧头飙升 35 倍 | ❌ 暂缓上机，归档为离线研究 |
| **B. 仅调整 BA2 16 槽保头配额（`M1`）或弱分盲持（`M2`）** | 沙发照实拍跨头几乎全部在双头均高分在场时发生（`0/28` 由挤头或弱分短跌引起）；单开 `M1` 减跳 `0%`，开 `M2` 反而引入 `358` 拍盲持与 `35` 拍出画滞留 | ❌ 证伪，不投入固件改动 |
| **C. 第一性原理控制器（`M3+M4`：构图效用 + 施密特滞回 + 群位移摇镜自适应）** | 支持任意 $N$ 个兽头（不限双头），全 12,706 帧异头跳 **`2,027 → 697`（`-65.6%`）**，5 拍内折返 **`-77.7%`**，出画滞留 **`0` 拍**，快摇居中交接均值降至 **`1.10` 拍（~16 ms）** | 🧪 离线算法成立，但受限于下方固件物理边界暂不上机 |
| **D. 零新增安全内存页的单/两点轻量接入** | 逐字节核验显示现役 `BH-02d` 的 4 KiB 安全工作页**连续可用空余为 `0 B`**；单点取消自动事件无法区分用户手动索引 `0` 与自动索引 `0`，局部清事件更会引发**追踪器留旧头、PDAF 测距跑向新头的脑裂** | ❌ **NO-GO**（绝不牺牲稳定性与零回归） |

> **工程定案**：Z5II 固件层的 **AF 行为与对焦策略**至此正式收官于已充分实机验证的 **`v1.1.0`**（后续 **`v1.2.0`** 在保持纯原厂输出与 `v1.1.0` 逐字节一致的前提下，将构包器升级为可叠加、可重定位的契约化架构）。在现有硬件与安全边界下，我们拒绝为了局部边际收益引入高风险多挂点或未闭环内存扩容。真正治本且 0 风险的路径，是通过 **V4 模型训练** 压低中远景 `10–13 px` 小眼闪烁与框宽微抖——既能直接消除沙发照中占大半的**同头抖动**，也能从源头减少框宽微幅波动触发的自动区域翻盘。

---

## 三、深嵌兽眼片前焦（Issue #5）与兽装眼部拍摄/标注共识

### 1. 深嵌兽眼 PDAF 选格机理（[Issue #5](https://github.com/ye602a/FurryKON/issues/5)）
结合本项目的底层核验与社区公开 EXPEED 7 对焦研究（[Tony-Liu217/Nikon-Z8-Expeed7-AF-Research-and-Optimization](https://github.com/Tony-Liu217/Nikon-Z8-Expeed7-AF-Research-and-Optimization)、[KFusen/expeed7-NeuralAEAF](https://github.com/KFusen/expeed7-NeuralAEAF)）：
- 取景器显示的绿框与实际参与相位测距（PDAF）的眼槽属于不同管线；
- 当兽眼框较窄（水平跨度 `≤4` 列）时，相邻测距窗的水平交叠会拉入前方的外凸眼眶或鼻梁纹理，而飞机槽位在窄框分支走**无权重最小值（近景优先）**投票，因此偶尔稳定合焦在更靠前的眼眶/鼻头上；
- **重要避坑**：盲目把眼框固定缩小 50% 或硬缩成单格反而更容易落入窄框极小值与竖拍眼高门槛，属于反效果方案。后续将在拿到实拍成对 `.NEF` RAW 定性后，评估「V4 紧贴可见眼片标注 × 眼心距离加权多格融合」的受控对照。

### 2. 兽装拍照对焦与数据标注共识（同步回流 [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)）
- **拍照合焦落点**：优先以 **可见瞳孔中心** 为准（若纯黑深嵌瞳孔抓不到反差，对在同一眼片平面上的**瞳孔边缘、眼神光高光或网眼纹理**，避免对到向前凸出 1.5–4 cm 的毛绒外眼眶）。
- **AI 眼框标注规范（与 `OpenFurryAF-Data` 8 场景图解完全对齐）**：全尺寸、全眼型采用 **100% 统一口径**——始终紧贴**整个可见印刷眼片/眼网外缘**、排除外凸毛绒眼眶与假睫毛（侧脸遮挡可见 `<30%` 或全挡不脑补；弯月笑眼/发光 LED 照常标）；**不要在大眼白 / 偏心斜视眼上手工缩小成只框虹膜**（避免口径分裂与跨尺度回归抖动）。偏心瞳孔中心点人工标注不强制，留待后续大模型或专用算法探索补齐。

---

## 四、当前跨机型透明进度矩阵

| 机型 / 平台 | 当前状态 | 实际进展与边界 |
| :--- | :---: | :--- |
| **Nikon Z5II (`C 1.20`)** | ✅ **主力正式版 (`v1.2.0`)** | 5 层协同 + `BH-02d` 实机闭环 + `v1.2.0` 可叠加/可重定位契约化构包（纯原厂输出与 `v1.1.0` 逐字节一致） |
| **Nikon Z8 (`C 3.11` / `z8-extended C 4.71`)** | 🧪 **离线组装可用 · Phase 2 完整适配规划中** | `build-model / build-z8` 离线 Z8M1 组装已就绪，纯权重热加载优先面向 `YCX81/z8-extended`（`C 4.71`）；Phase 2 将推进完整适配与独立验证 |
| **Nikon Z6III (`C 2.01`) & Z50II (`C 1.11`)** | 🎉 **Z6III 骨架命中 · Z50II 招募中** | 社区已回传 Z6III `C 2.01` 脱敏 `probe_report.json`（`PCNNP 754` `5,681` 骨架与 `RANK754` 100% 命中，纯内存态 `M6GA` 实拍已跑通）；Z50II `C 1.11` 待首份双读报告（[Discussion #6](https://github.com/ye602a/FurryKON/discussions/6)） |
| **Nikon Z7 II / Z6 II（双 EXPEED 6）** | 🧪 **纯整数离线研究预览** | 彩色 `B2-PureFix+V32` 与灰度 `G4+V32` + ARMv7-A `SMLAD` 0-bit 参考已开源于 `experimental/dual_expeed6/`；尚未物理真机验证（[Discussion #4](https://github.com/ye602a/FurryKON/discussions/4)） |

---

## 五、坦诚说明：项目当前面临的 4 个真实困境（以及你最能帮上忙的地方）

FurryKON 是一个由社区驱动的纯开源研究项目，我们已经把单机可控范围内的底层工程基本推到极限，目前真正卡住下一阶段跃迁的，是下面 4 个非常具体的现实瓶颈：

1. **困境 1 · 跨场次真实数据严重不足（决定 V4 识别上限的核心瓶颈）**
   - Z5II 固件层 5 层协同已经逼近安全天花板，但远景 `10–13 px` 小眼抖动、轻度失焦恢复、Kig / 写实 / 异形 / 黑白高反差兽设的泛化，**靠改固件救不了，只能靠真实跨场次数据升级 V4 模型**。
   - **你可以这样帮**：欢迎毛主与摄影师通过独立上游跨品牌项目 [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data)（坚持公开仓零原图、严格非生成式 AF 专用、随时可撤回，先看[毛主 60 秒说明](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md)）或加入跨品牌开放兽装数据标注交流 QQ 群 **`1138899741`** 共同补齐中远景与困难场次素材。
2. **困境 2 · 固件侧内存与整机仿真边界（自动区域多人算法落地难）**
   - 离线仿真已证实第一性原理算法（`M3+M4`）可大幅减少多人自动区域跨头跳，但在缺乏更大安全独占工作内存与全流程开机/取景/关机/DMA 整机验证前，我们坚持安全第一、不冒变砖与脑裂风险。
   - **你可以这样帮**：欢迎熟悉 EXPEED 7 RTOS 内存布局、多核并发或开源相机仿真环境的开发者交流共建。
3. **困境 3 · Issue #5 深嵌兽眼 PDAF 缺少成对对比 RAW**
   - 机理与社区公开研究已经对齐，但缺“同一机位、同一兽头下：单点 AF 精准合焦 vs 主体侦测前焦到眼眶/鼻头”的成对 `.NEF` RAW 样本，没有真 RAW 不会盲改测距权重。
   - **你可以这样帮**：若您在 Z5II / Z8 上稳定复现深嵌兽眼片前焦，欢迎在 [Issue #5](https://github.com/ye602a/FurryKON/issues/5) 协助提供成对 `.NEF` 或脱敏裁剪图 + EXIF 对焦数据。
4. **困境 4 · 缺乏 Z6III / Z50II / Z7 II / Z6 II 物理机身实测**
   - 个人手持机身与精力有限，无法在不接触真机和双读校验的前提下盲目放出跨机型固件包。
   - **你可以这样帮**：
     - **Z6III (`C 2.01`) / Z50II (`C 1.11`) 机主**：零刷机风险跑一次 `probe-expeed7`，到 [Discussion #6](https://github.com/ye602a/FurryKON/discussions/6) 贴出几 KB 纯文本 `probe_report.json`（严禁上传 `.bin`）；
     - **Z7 II / Z6 II 机主与 EXPEED 6 开发者**：到 [Discussion #4](https://github.com/ye602a/FurryKON/discussions/4) 协助核对原生帧格式与实机测试。
