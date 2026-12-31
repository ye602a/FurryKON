# Attribution, License Scope, and Risk Notice

v1.5.0 · `model/weights/furrykon_754_v4_1_weights_fp16.npz` SHA-256 `7522e4dc2c767ed17edfb916ff06500e9978de87c27f3e35df58a55c5d0d9bd7` (legacy golden `V3.3C` SHA-256 `9969f802b70f797db61fadf1aaa467da5b5659d868c6a740b9f3590dbd2846ba`) · `model/weights/furrykon_754_v3_3c_designB_curves.json` (LF) SHA-256 `364788fbe86fc7e02cc0408900295df8ea394f2b50c76e83d344d8a5d636a9f9`

## 1. License Scope & Clean-Room Boundary

This repository contains original tooling source code, clean-room trained FP16 weight arrays, calibrated probability curve parameters, original AArch64/BA2 firmware patch payloads verified solely via cryptographic SHA-256 pre-checks, original icon assets, desktop companion software, and sanitized technical documentation.

- **Zero Vendor Firmware or Keys Included**: This repository contains **0 bytes** of Nikon firmware images, decryption keys, stock ARM64/BA2 instructions, stock model headers/microcode, unmodified stock rank-tables, or pre-assembled `.zplugin` packages. Users must supply their own lawfully obtained original camera firmware backup locally to assemble target binaries.
- **License**: Original FurryKON materials are licensed under **CC BY-NC-SA 4.0** with the [Commercial Photography Permission (`EXCEPTIONS.md`)](EXCEPTIONS.md). Two explicit dual-license exceptions are granted by the sole author: (1) the general-purpose Z5II SD 754 loader sources under [`z5ii/sd_loader/`](z5ii/sd_loader/LICENSE-DUAL.md) are dual-licensed under **CC BY-NC-SA 4.0 OR PolyForm-Noncommercial-1.0.0** (both with the Commercial Photography Permission) so clean-room Fenestra-based runtimes such as [Konestra-Z5II](https://github.com/ye602a/Konestra-Z5II) can integrate the pinned loader sources without license friction; (2) the clean-room `BH-02d` reference strategy C implementation and RFC v0.2 (`6f3a1d7`) test vectors under [`strategies/bh-02d/`](strategies/bh-02d/LICENSE-DUAL.md) are dual-licensed under **GPL-3.0-only OR CC-BY-NC-SA-4.0** so cross-camera repositories (`z8-extended`, `expeed7-models`, and Fenestra ports) can share one canonical source. This license grants no rights over Nikon firmware or third-party proprietary software. Assembled outputs incorporating user-supplied vendor containers are strictly for personal/local use and must not be redistributed.

## 2. Design System & Community Acknowledgements

This project stands on the shoulders of the open Nikon EXPEED 7 research community and collaborative creators:

- **FPW UIKIT** — Desktop Studio visual design system (`studio/fpw_studio_ui.html`) authored by **折纸千野** (used with permission).
- **AnyZcam (`ZFlashCore` / `ZFlashKit` / `ZFlashCli` / `cardtool`)** — Clean-room EXPEED 7 SAPP transaction flashing & SAPLUGIN v6 offline verifier ([AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore), [AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit), [AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli), [AnyZcam/cardtool](https://github.com/AnyZcam/cardtool); `z5ii/third_party/mksappatch.py` adapted from a4e9eb9 with two Z5II C 1.20 changes to `FW_VERSIONS` and NOR EG `EXTENTS`, redistributed under CC BY-NC-SA 4.0).
- **WonderLantern (`Fenestra` / `z8-qemu` / `nikon-fw-key-tool`)** — EXPEED 7 runtime architecture, `.wlm` module format, and Commercial Photography Permission model ([WonderLantern/Fenestra](https://github.com/WonderLantern/Fenestra), [WonderLantern/z8-qemu](https://github.com/WonderLantern/z8-qemu), [WonderLantern/nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool)). The named firmware tool excludes Z5II.
- **YCX81 (`expeed7-models` / `z8-extended` / `fenestra-z8`)** — EXPEED 7 IPU model layout documentation, benchmark methodology, modular Z8 firmware extensions, and Z8 emulation work ([YCX81/expeed7-models](https://github.com/YCX81/expeed7-models), [YCX81/z8-extended](https://github.com/YCX81/z8-extended), [YCX81/fenestra-z8](https://github.com/YCX81/fenestra-z8)). Z8 offline Z8M1 assembly and stock C 3.11 offline/QEMU composition are verified; physical Z8 live AF remains pending, and `fenestra-z8` is emulation-only.
- **Make-Z63-Great-Again (`M6GA-Loader` / `M6GA-Fenestra`) & `@AUTOlightup`** — Community Z6III (`C 2.01`) pure-RAM porting research and live verification notes ([docs/z6iii_c201_m6ga_port_notes.md](docs/z6iii_c201_m6ga_port_notes.md)).
- **XinmiaoZhao (`NikonFirmwarePatch`)** — Clean-room firmware patching discipline, compatibility profile contracts, and verification standards ([XinmiaoZhao/NikonFirmwarePatch](https://github.com/XinmiaoZhao/NikonFirmwarePatch)).
- **Ran-ying / Z63**, **South-Bridge / z8-single-point-subject-detection**, and **ShiSheng233 / NLoader** — EXPEED 7 AF, loader, and community research.

## 3. Experimental Use & Liability Disclaimer

**English**:
The models, firmware patches, rank-table calibrations, and tools in this repository are experimental and unofficial. Building, installing, or using modified camera models or firmware patches can cause data loss, memory card corruption, autofocus malfunction, or permanent camera damage ("brick risk"). Users must independently verify backups, evaluate risks, and decide whether to install them. Do not rely on experimental builds for irreplaceable or mission-critical shoots. To the maximum extent permitted by applicable law, the authors and contributors provide this project **"AS IS"** without warranty of any kind and accept no liability for any camera damage, data loss, or other damages arising from its use.

**简体中文**：
本仓库提供的模型权重、曲线标定参数、固件补丁构建脚本与桌面工具均为非官方实验性研发成果。构建、安装或使用自定义机内模型及固件补丁可能造成数据丢失、存储卡损坏、对焦异常或相机永久损坏（变砖风险）。使用者须独立完成双读原厂备份、自行评估风险并决定是否上机，切勿将实验性版本直接用于不可重拍的关键商业任务。在适用法律允许的最大范围内，作者及贡献者按“现状（AS IS）”提供本项目，不作任何明示或默示担保，亦不对使用本项目及其产物造成的任何相机损坏、数据丢失或其他损失承担责任。
