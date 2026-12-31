# FurryKON-744 v2（零固件钩子通用 EXPEED 7 实验预览 / Experimental Zero-Hook Preview）

*English version below.*

> [!WARNING]
> **实验性离线预览（尚未在物理相机上实拍验收）**
> 本分支提供的 `FurryKON-744 v2` 权重已通过 **EXPEED 7 硬件位精确（RTZ-FTZ）OpenCL 四套件离线仿真（8,650+ 帧）** 与容器完整性审计，但**尚未在实体相机上实拍验证**。欢迎使用 **Z5II (`z52-fxcore`) / Z8 (`z8-extended`) / Z6III / Zf (`zf-mods`) / Z50II** 纯权重加载器的社区朋友在受控环境下试测并反馈实拍表现！

---

## 1. 为什么做 `FurryKON-744`？（解决纯权重加载器的痛点）

- 原主线 **`FurryKON-754`（`V4.1` / `V3.3C`）** 借用尼康飞机（`754`）槽位：它必须配套固件侧 `BH-02d` 稳眼、`min_eye_px=2` 与 `RANK754` 曲线；在**纯权重热替换器**上裸跑 `754` 会出现正脸左右眼高频乱跳与中远景小眼丢框。
- **`FurryKON-744 v2`** 直接面向尼康原生 **Birds（鸟类，IPU `744`）** 槽位重新训练：
  - **0 字节自定义 AF 固件钩子**：直接吃满尼康出厂 `744` 管线的 **`1 px` 原生小眼准入**、**原生双目左右眼仲裁 + `< >` 切眼**与 **`1.8×` 动态 ROI**；
  - **边界透明说明**：
    1. 占用原厂 **Birds（鸟类）** 槽位（纯权重热切器可一键还原内置鸟类模型）；
    2. 在 **6–8 个兽装同框的极拥挤聚会帧** 中仍会受原厂 `BA2 Job 744` 固定 32 槽 FIFO 硬件上限约束（身体/头部候选可能被眼部候选挤出），因此 **不替代** 具备完整 5 层固件配套的 `754 V4.1` 旗舰主线（如 `Konestra-Z5II`）。

---

## 2. 两款洁净室权重与选型建议（0 尼康原厂字节）

本仓库仅托管纯 FP16 权重 `.npz`（0 尼康字节、0 NaN/Inf/次正规数），请用下方一条命令结合你自己的原厂固件在本地合成 `Z8M1` `.BIN`：

| 变体 | 权重文件（`model/weights/`） | 参数流 CRC32 (`1,509,440 B`) | 定位与建议 |
|---|---|---|---|
| **`hbal`（默认推荐）** | `furrykon_744_v2_swa_hbal_weights_fp16.npz` | `2f706975` | **均衡主力**：保头框与高轨迹存活（`89.9%`），盲测零误报 `94.9%`，226 帧视频双强头 `35/83`，左右眼极性 `100.0%` |
| **`cal`（极限追眼对照）** | `furrykon_744_v2_swa_cal_weights_fp16.npz` | `e925df4a` | **极限追眼 & 超净零误报**：226 帧录像命中 `391/508`（原屏 `341`），盲测零误报 `96.2%`（仅 4 FP），R82 眼部 `79.2%` / 小眼 `77.0%`，左右眼极性 `100.0%`（代价：大聚会拥挤帧头部召回略低） |

### 四套件 EXPEED 7 OpenCL 硬件位精确离线盲测对比（均未上真机实拍）

| 配置 | 固件钩子 | Blind 零误报 (Idle / AF-ON, N=79) | 散焦 Mild Eye AP | R82 8000帧 Eye / SmallEye / Far | R82 存活 / 原厂双目眼跳 | 226帧录像总命中 (原屏) | A+B 鼻框 / B 同眼双框 | 左右眼极性准确率 |
|---|---:|---|---:|---|---|---:|---:|---:|
| `V4.1 a55`（`754` + 5 钩子主线） | 5 | 91.1% (14 FP) / N/A | 0.311 | 66.3% / 61.5% / 75.6% | 92.4% / (~1.5% BH-02d) | 389/508 (324) | 0 / 0 | N/A |
| `V4.1 a55`（`754` 0 钩子裸跑） | **0** | 91.1% (13 FP) / N/A | 0.290 | 62.1% / 57.3% / 70.6% | 92.4% / 18.8% (无仲裁) | 340/508 (283) | 0 / 0 | N/A |
| **`744 v2 SWA HBal`（均衡推荐）** | **0** | **94.9% (7 FP)** / 88.6% | **0.312** | **77.8%** / **75.6%** / **80.4%** | **89.9%** / **6.09%** | 382/508 (**330**) | **0 / 0** | **100.0% (301/301)** |
| **`744 v2 SWA Cal`（极限追眼）** | **0** | **96.2% (4 FP)** / **92.4%** | **0.321** | **79.2%** / **77.0%** / **82.8%** | 80.1% / **4.79%** | **391/508 (341)** | **0 / 0** | **100.0% (306/306)** |

---

## 3. 一键本地合成（适配 `z52-fxcore` / `z8-extended` / `z502` / RFC v0.2）

### 方式 A：合成 `Z8M1` `PCNNP744_*.BIN`（直接丢进 `SD:/IMPORT/PCNNP/` 或 Z8/Z50II 加载器）

准备你自己的未加密原厂 `pcnnp_744_birds.bin`，或任意包含原厂 `PCNNP 744`（SHA-256 `c5b564ff...93f72`）的本地备份（Z5II `C 1.20` `P0`/`EG`、Z8 `C 3.11` `MAIN` 均可，脚本自动扫描定位，零硬编码偏移）：

```bash
# 均衡推荐版（生成 1,543,790 B Z8M1：slot=0, hdr=0xB0, tag=4，0 不可变字节差异）
python3 furrykon_cli.py build-744-model \
  --variant hbal \
  --stock /path/to/your_stock_pcnnp744_or_p0_or_eg.bin \
  --out /tmp/PCNNP744_FURRYKON_HBAL.BIN

# 极限追眼对照版
python3 furrykon_cli.py build-744-model \
  --variant cal \
  --stock /path/to/your_stock_pcnnp744_or_p0_or_eg.bin \
  --out /tmp/PCNNP744_FURRYKON_CAL.BIN
```

- **`Wayne-u/z52-fxcore` 用法**：将生成的 `.BIN` 放入 `SD:/IMPORT/PCNNP/`，在机内「照片拍摄 → `AI识别增强` → `加载SD模型`」选择加载至 **鸟类（744）** 槽，拍摄时主体识别切换为 **鸟类（Birds）** 即可体验。

### 方式 B：零原厂固件导出 RFC v0.2 `pcnnp744-v1` 主体包（对齐 `YCX81/expeed7-models` PR #9）

```bash
python3 furrykon_cli.py export-744-pack \
  --variant hbal \
  --out build/subject_pack/pcnnp744-v1 \
  --emit-zsp2
```

---

## English Summary

> [!WARNING]
> **EXPERIMENTAL OFFLINE PREVIEW — NOT YET TESTED ON PHYSICAL HARDWARE**
> Verified across 8,650+ frames on a bit-exact EXPEED 7 RTZ-FTZ OpenCL simulator and container integrity checks, **not yet field-tested on a real camera**. Community hardware feedback on Z5II (`z52-fxcore`), Z8 (`z8-extended`), Z6III, Zf (`zf-mods`), and Z50II is very welcome!

- **Goal**: Provide a **zero-firmware-hook (`0-Hook`)** universal EXPEED 7 fursuit AF prototype targeting Nikon’s native **Birds (`pcnnp744-v1`)** slot, which natively includes `1 px` minimum eye extent, built-in dual-eye L/R arbitration + `< >` switching, and `1.8×` dynamic ROI—avoiding the eye-jumping and small-eye drop seen when running `754` weights without companion firmware hooks.
- **Clean-room hygiene**: This branch ships **only** pure FP16 `.npz` weights (`0` Nikon bytes, `0` NaN/Inf/subnormals). Use `python3 furrykon_cli.py build-744-model --variant hbal|cal --stock <your_stock_744_or_dump> --out <out.BIN>` locally to build a `1,543,790 B` `Z8M1` v1 (`slot=0, hdr=0xB0, tag=4`) container with `0` immutable graph-byte diffs, or `export-744-pack` for a zero-firmware RFC v0.2 `pcnnp744-v1` package.
- **Known trade-off**: Heavily crowded 6–8 subject frames still hit the stock `BA2 Job 744` 32-slot FIFO limit, so `744` complements—and does not replace—the primary 5-hook `754 V4.1` track on full-companion firmwares.
