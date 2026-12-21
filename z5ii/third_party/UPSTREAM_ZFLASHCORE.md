# Upstream Attribution — `mksappatch.py`

`mksappatch.py` in this directory is redistributed unmodified from **[AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore)** (`host/mksappatch.py`) under **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**, matching FurryKON's license.

- **Related Upstream Open-Source Tools**:
  - [AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit) ([anyz.cam](https://anyz.cam)) — GUI card preparation & `.zplugin` installer/reverter (macOS 12+ & Windows 11).
  - [AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore) — SD/CFexpress service-boot payload (`SAPPLED.BIN`).
  - [AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli) — Cross-platform Go CLI (`GUIDE-PRODUCTION.md` & `GUIDE-DEV.md`).
  - [AnyZcam/cardtool](https://github.com/AnyZcam/cardtool) — Cross-platform MBR+FAT32 memory card preparation tool.
- **Purpose**: Pure-Python deterministic SAPLUGIN v6 (`.zplugin`) delta-patch serializer and full offline replay verifier (`build_verified` / `verify_patch`).
- **Clean-Room Verification**: Contains **0 bytes** of Nikon firmware, keys, or vendor binaries.
- **Usage**: Invoked strictly offline during local `.zplugin` construction; no device communication is performed by this module.
