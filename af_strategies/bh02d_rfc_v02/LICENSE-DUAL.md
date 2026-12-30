# Dual-License Grant for `af_strategies/bh02d_rfc_v02/`

As the sole copyright holder and original author of the portable, camera-agnostic **BH-02d** C11 reference strategy and its official RFC v0.2 conformance test vectors located under `af_strategies/bh02d_rfc_v02/` (`bh02d.h`, `bh02d.c`, `bh02d_rfc_v02_test_vectors.json`, `bh02d_rfc_v02_test_vectors.json.license`, and `vectors.py`), **ye602a (折纸千野)** hereby grants an explicit dual license over these files under **either**:

1. **GNU General Public License v3.0 only (`GPL-3.0-only`)** — enabling direct integration into GPL-3.0 EXPEED 7 runtimes such as [`YCX81/z8-extended`](https://github.com/YCX81/z8-extended) and compatible multi-camera ports; **OR**
2. **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (`CC-BY-NC-SA-4.0`)**, together with the Commercial Photography Permission in [`../../EXCEPTIONS.md`](../../EXCEPTIONS.md).

## Scope Exclusions

- This dual-license grant applies **exclusively** to the clean-room, camera-agnostic BH-02d C11 reference strategy and test-vector files inside `af_strategies/bh02d_rfc_v02/`.
- FurryKON neural-network weights, calibrated RANK curves (`model/`), camera-specific legacy assembly payloads (`z5ii/`, `z8/`), custom wolf icon assets (`assets/`), and desktop Studio files (`studio/`) remain exclusively under **CC BY-NC-SA 4.0 + `EXCEPTIONS.md`** (and `z5ii/sd_loader/` retains its own separate dual-license grant under `z5ii/sd_loader/LICENSE-DUAL.md`).
- Upstream RFC v0.2 interface headers (`e7_af_strategy_v0.h`, pinned by SHA-256 in `rfc_v02.lock`) are **not** bundled here and remain governed by their upstream license in `YCX81/z8-extended`.
- No rights are granted over any Nikon firmware images, vendor binaries, decryption keys, or third-party code.
