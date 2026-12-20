# Upstream Attribution — `mksappatch.py`

`mksappatch.py` in this directory is redistributed unmodified from **ZFlashCore** (`host/mksappatch.py`) under **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**, matching FurryKON's license.

- **Purpose**: Pure-Python deterministic SAPLUGIN v6 (`.zplugin`) delta-patch serializer and full offline replay verifier (`build_verified` / `verify_patch`).
- **Clean-Room Verification**: Contains **0 bytes** of Nikon firmware, keys, or vendor binaries.
- **Usage**: Invoked strictly offline during local `.zplugin` construction; no device communication is performed by this module.
