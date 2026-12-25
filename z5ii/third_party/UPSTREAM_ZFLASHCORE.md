# Upstream Attribution — `mksappatch.py`

FurryKON (since v1.0.4) redistributes an adaptation of [AnyZcam/ZFlashCore host/mksappatch.py](https://github.com/AnyZcam/ZFlashCore/blob/a4e9eb9/host/mksappatch.py) under CC BY-NC-SA 4.0. The local revision `20d4654` makes two changes relative to `a4e9eb9` for Z5II C 1.20.

1. `FW_VERSIONS["z5ii"]` changes from `0x0001000A` to `0x00010014`.
2. `EXTENTS[("z5ii", "nor-eg")]` changes from 80,050,549 to 79,915,381 bytes. The base and unit size are unchanged.

The public payload catalog still describes C 1.10. Verify payload compatibility independently. These changes do not establish a C 1.20 NISI baseline.

- **Related Upstream Open-Source Tools**:
  - [AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit) ([anyz.cam](https://anyz.cam)) — GUI card preparation & `.zplugin` installer/reverter (macOS 12+ & Windows 11).
  - [AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore) — SD/CFexpress service-boot payload (deploy `SAPP-Z5II-*.bin` as `SAPPLED.BIN`).
  - [AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli) — Cross-platform Go CLI (`GUIDE-PRODUCTION.md` & `GUIDE-DEV.md`).
  - [AnyZcam/cardtool](https://github.com/AnyZcam/cardtool) — Cross-platform MBR+FAT32 memory card preparation tool.
- **Purpose**: Pure-Python deterministic SAPLUGIN v6 (`.zplugin`) delta-patch serializer and full offline replay verifier (`build_verified` / `verify_patch`).
- **Clean-Room Verification**: Contains **0 bytes** of Nikon firmware, keys, or vendor binaries.
- **Usage**: Invoked strictly offline during local `.zplugin` construction; no device communication is performed by this module.

The FurryKON curve input is separate from the upstream serializer. Its LF SHA-256 is `364788fbe86fc7e02cc0408900295df8ea394f2b50c76e83d344d8a5d636a9f9` for `model/weights/furrykon_754_v3_3c_designB_curves.json`.
