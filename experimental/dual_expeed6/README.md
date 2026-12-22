# Dual EXPEED 6 · Nikon Z7 II / Z6 II

> [!WARNING]
> **Experimental Research Preview — Pure-Integer Weights & Reference Implementation Only**
>
> 未在物理 Z7 II / Z6 II 真机实测。这里没有可刷相机的 `.BIN`。下列命令只在电脑上运行，不写相机，没有刷机变砖风险。**请勿把导出的权重当固件使用。**
>
> Neither body has been tested in person. These desktop commands never write to a camera and carry no flashing risk. **No flashable firmware is supplied. Never flash exported weights.**

## 一分钟上手 / One-minute start

在本目录运行。Python 3.10+ 和 NumPy 即可核验和导出。处理照片另需 Pillow。输出请选择仓库外的新路径。
Run here with Python 3.10+ and NumPy. Only image I/O needs Pillow. Choose fresh output paths outside the repository.

```sh
python -m pip install "numpy>=1.24" "Pillow>=9.1"
python -B -O e6_ref_infer.py verify
python -B e6_ref_infer.py infer --model color --image photo.jpg --json-out ../../../color.json --save-vis ../../../color.png
python -B e6_ref_infer.py infer --model gray --image photo.jpg --orientation 90 --sensitivity high --save-vis ../../../gray.png
python -B e6_ref_infer.py export --model gray --format c-header --out-dir ../../../e6-export
python -B e6_ref_infer.py export --model color --format bin --out-dir ../../../e6-export
```

橙框是复核后的头候选，青框是眼候选。**只有绿框是最终落点**。只有候选、没有绿框表示未达到搜索条件。照片先按 EXIF 转正，再缩放至 `384×256`，非 3:2 画面会拉伸。灰度照片模拟与原生读帧有差异。

Orange marks verified head candidates and cyan marks eye candidates. **Green marks the chosen target.** No green box means no acquisition. Photos are EXIF-normalized then stretched to `384×256`. Converted photos approximate native inputs. For exact Y8, pass a `uint8[256,384]` array to `Cascade("gray").infer(frame)`.

## 三段式级联 / Three-stage cascade

```text
384×256 RGB8 → 144×96 BGR → Focus 2×2 ───────────────────────┐
384×256 Y8   → 384 samples → 16×256 LUT → contrast 4×4×6 ───┤
                                                             ↓
Stage 1    Top-4 heads + auxiliary body         全画面搜索
    ↓      1.5× context per head from the original frame
Stage 1.5  32×32 V32 → re-score + refine boxes  原图高清复核与框微调
    ↓      1.25× context around the winner
Stage 2    64×64 eye network                    仅第一名进入眼网
    ↓
           no lock / head / strong eye          不锁定 / 稳头优先 / 强眼接管
```

- 彩色 B2 采用单尺度头网。灰度 G4 以单字节 Y8 为输入，采样 384 点估算亮度再选表。每个 `4×4` 块生成四个居中亮度通道，加上两档局部极差增益。双尺度头候选合并去重。两个模型都从原图裁块复核，避开搜索阶段的降采样。
- Color B2 searches at one scale. Gray G4 samples 384 luminance points to select a LUT row. Each Y8 block yields four centered quadrant averages plus `min(range,127)` and `range >> 1`. G4 merges two head scales. Both models resample verification crops from the original input.
- 方向参数 `0 / 90 / -90` 表示裁块顺时针旋正角度，输出框映回输入画布。JSON 的 `stage1` 是初选，`raw` 的 `3/6/7` 分别表示身、复核后的头和眼。`passed` 为几何筛选前的续锁、搜索判定。`search`、`keep` 记录头、符合几何条件的眼及眼分，缺眼时分数为 `-9999`。单帧最终输出使用搜索线。
- Orientation rotates crops clockwise and maps boxes back. Each candidate is `[score_q, [left, top, right, bottom]]`. Divide edges by 256 for canvas pixels. Scores use 128 units per logit. `stage1` precedes verification. `raw` groups body, refined head and eye as `3/6/7`. `passed` lists keep/search flags before geometry checks. `search` and `keep` report head, eligible eye and eye score (absent = `-9999`). Only a strong eye inside an acquired head takes over. No temporal tracking runs here.

## 基准与限制 / Evidence and limits

| 方案 / Model | 计算与部署包 / MAC & bytes | 作者报告或离线结果 / Reported metric | 范围 / Scope |
| --- | --- | --- | --- |
| B2-PureFix+V32 · color | 5.77M / 63.7 KB | 头召回 Head recall 39.51% / 41.98% · Eye AP30 37.86% / 47.19% | 兽装历史照片 / historical photos |
| G4+V32 · gray | 7.96M / 68.5 KB | 头召回 Head recall 44.44% / 28.40% · Eye AP30 28.28% / 23.31% | 同组照片 / same photos |
| [Z7 II · z7ii-extensions v0.40 · 鸟类 / birds](https://github.com/JKWTCN/z7ii-extensions/blob/73e700295392cdf10fe55b08fa93d8cd63b7747a/docs/bird-af.md) | — | CUB 头命中 / head hits 3,120 / 5,785 (53.93%) | 作者定义的命中 / source-specific hit criterion |
| [Z7 II · PR #28](https://github.com/JKWTCN/z7ii-extensions/pull/28) · [猫狗 / pets](https://github.com/ADTouGou/z7ii-extensions/blob/5e7af4f20855b8bac8ee40d1b976bb4c19916c7b/tools/pet_af/RESULTS.md) | 16,136 B 头网 / head only | Oxford head AP50 24.72% | 提案，747 张验证正例 / proposal, validation positives only |
| [初代 Z7 · original Z7](https://github.com/tylermcm/nikon-z7-extensions/blob/510c6a56f134/notes/SUBJECT_DETECTOR.md) | 3.6M / tile | 鸟首锁正确 / correct first lock 30.6% | 模拟回放，空图误锁 10% / simulation at 10% false locks |

**这些数值不能横向排名。** 前两行是常规中长焦构图的历史回看，81 张正图的头长边占画面短边 10%–55%，另有 79 张负图。斜线前后为同组照片的传感器方向与直立方向。头按 IoU ≥ 0.50 计过线候选，眼 AP 按 IoU ≥ 0.30 且受头框门控。社区各行的主体、分母、评价指标和计算范围均不同，空栏表示没有采用同口径数字。

**The columns use different protocols.** The first two rows replay 81 positives at typical telephoto framing (head length 10%–55% of the short edge) and 79 negatives in sensor/upright order. Head recall uses thresholded candidates at IoU ≥ 0.50. Eye AP uses head-gated detections at IoU ≥ 0.30. Community metrics cover different subjects, denominators and workloads. Dashes indicate no like-for-like budget.

**跨场次会漂移。** 一段灰度回放中有 50 帧第一名匹配近似真值，但最高分仅为 −32，全部低于 −15 搜索线。彩色历史照片的改善也未在两份验证划分上复现。近景框偏小、空景误锁和漫展远景漏检仍需验证。请勿据此推断连续合焦率。

**Thresholds drift across sessions.** In one grayscale replay all 50 correctly ranked first choices against approximate labels fell below −15, peaking at −32. Color improvements on historical photos did not repeat on two validation splits. Close-up under-sizing, empty-scene false locks and distant misses remain open. No continuous focus rate has been measured.

| 灵敏度 / Sensitivity | 头搜索线 / Head search q | 试用建议 / Use |
| --- | ---: | --- |
| `normal` | −15 | 冻结离线校准基线 / frozen offline baseline |
| `high` | −31 | 实验性，暗场漏检时对照空景误报 / experimental, check dim scenes and empty frames together |
| `low` | +1 | 实验性，杂乱背景误锁时检查漏检 / experimental, check misses in busy backgrounds |

高低档分别给全部判线加 −16、+16，不能保证解决上述漂移。The offsets apply to all cuts, including strong eye. Neither offset guarantees recovery.

## 复现与移植 / Reproduction and porting

`verify` 在内存核对四个资产及重建流 SHA-256。最坏预算为一次搜索、四次复核和一次眼网，分别为 **5,774,656 / 7,960,768 MAC**。部署包 **63,716 / 68,498 B** 包括独立的 40 字节控制块，不含代码、激活和归档开销。7 帧逐层比对与冻结 ARMv7-A 记录相差 0 bit。该结论只覆盖离线整数一致性。

`verify` checks the four assets and reconstructed streams in memory. Worst-case convolution counts include four verifications and one eye pass. Byte totals include the 40-byte control block and exclude code, activations and archive overhead. Seven-frame parity with frozen ARMv7-A traces establishes offline integer consistency only.

- `bin` 导出主网、复核网和级联控制块。按此顺序拼接可复算规格中的总摘要。请使用级联阈值，主网尾部仅保留原始单网参数。导出按文件原子写入、拒绝覆盖，中途失败会回滚本次已生成文件不留残片，目标文件系统需支持硬链接。
- `bin` emits base, verifier and control in combined digest order. Use cascade thresholds from the control block. The base trailer retains its original standalone thresholds. Output is atomic per file, refuses existing paths, rolls back newly created files on mid-export failure, and requires hard links.
- `c-header` 导出可直接包含的静态数组，例如 `#include "e6_gray_weights.h"`。依照规格读取小端整数，未对齐的偏置先复制到对齐内存。
- `c-header` emits three static byte arrays per model. Read little-endian fields into aligned storage. [C99 kernels](ref_c/e6_smlad_ref.h) use ACLE `__smlad` on SIMD32 targets and portable scalar arithmetic elsewhere. They provide primitives only. The [Python reference](e6_ref_infer.py) defines scheduling, box decoding and selection.

## 招募真机共测者与开源插件开发者 / Owners and plugin developers wanted

1. 核实原生 `384×256 Y8` 和彩色帧的读出、行距与方向。Check native Y8 and color frame access, stride and orientation.
2. 实测副 E6 双核整帧时延、抖动与超时。Measure frame latency, jitter and timeouts on both secondary E6 cores.
3. 按场次用三档灵敏度分别记录首捕、续锁和空景误报。Compare acquisition, retention and false locks by session at all three settings.
4. 对照成片确认原厂 AF-C 闭环实际合焦。Verify closed-loop stock AF-C lens focus against captured photographs.

请通过 [OpenFurryAF-Data](https://github.com/ye602a/OpenFurryAF-Data) 的授权和脱敏流程参与（跨品牌开放兽装数据标注交流 QQ 群：**`1138899741`**），公开讨论只发脱敏汇总。Follow the [consent FAQ](https://github.com/ye602a/OpenFurryAF-Data/blob/main/docs/FAQ_for_fursuiters.md) or join QQ group **`1138899741`**, and share only redacted summaries in public.
