# AGENT_MERGE_GUIDE.md — Automated Clean-Room Integration Protocol for AI Agents

> **Target Audience**: AI Coding Agents (Antigravity, Claude Code, OpenAI Codex, Cursor, etc.) asked by a user to verify, assemble, and prepare **FurryKON** (`V3.3C` + `Z5II Stage 2A/2B/2C BH-02c`) locally for a **Nikon Z5II (C 1.20)** or **Nikon Z8 (C 3.11)**.

---

## 1. Strict Preconditions & Safety Red Lines

Before executing any command, verify ALL of the following:
1. **100% Clean-Room Rule**: This repository contains **0 bytes** of Nikon firmware, stock instructions, decryption keys, or `.zplugin` files. Never commit user firmware dumps (`P0_*.bin`), extracted stock binaries, or assembled `.zplugin` files to Git.
2. **Camera-Specific `P0_read1.bin` Hash Rule (IMPORTANT!)**:
   - **Nikon Z5II C 1.20 (`ZFlashCore` / SAPP / `.zplugin`): NO DECRYPTION KEY NEEDED.** The user dumps their own plaintext 128 MiB SPI NOR backup (`P0_read1.bin` & `P0_read2.bin`) via `SAPPLED-Z5II.BIN` (SD **Slot 1**, USB `VID_1209&PID_0001`).
   - **Per-Body Calibration Tail**: Every Z5II body has unique factory calibration and serial data in NOR Units `1432..2047`, so the **full 128 MiB `P0_read1.bin` SHA-256 WILL DIFFER from camera to camera**. Always verify with `python furrykon_cli.py verify-dump`, which checks the camera-invariant fingerprints:
     - Size == `134,217,728` bytes (`128 MiB`)
     - BootLoader (`0x000000..0x160000`) CRC-32 == **`96372dab`**
     - Stock EG (`0x160000..0x4D96975`) SHA-256 == **`d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c`**
     - Stock `PCNNP 754` (`P0 0x025F0000`, `1,540,736 B`) SHA-256 == **`3962a9c1c2f2e0fb298cde36fa4254805d7d19495af88e732c33417c83db3c44`**
     - Stock `754` Rank-Table (`P0 0x01F7E3AC`, `48,068 B`) SHA-256 == **`3f5bb2f98df106cbaa2e0a3b7e4e4a282f675774138f88bf5496c12de2919a32`**
   - **Strict Firmware Version Fence**: If ANY of the above 4 hashes fails (e.g., Z5II running C 1.00 / C 1.10 / C 1.30+), **STOP IMMEDIATELY**. Do not attempt to patch non-C 1.20 firmware.
3. **Nikon Z8 C 3.11 (Tier 0 Fenestra SD Hot-Load)**:
   - Official `Z_8_0311.bin` is encrypted; Z8 users locally extract their own stock `pcnnp_754_airplane.bin` (SHA-256 `3962a9c1...c44`) using open-source `nikon-fw-key-tool`, then run `furrykon_cli.py build-z8` to emit `PCNNP754_FURSUIT_V3_3C.BIN` (RAM hot-load only, zero ROM writes).
4. **Never Flash Without Explicit Human Confirmation**:
   - Build, hash-verify, and show the full verification JSON to the user first.
   - Require the user to confirm dual-read golden backup (`P0_read1.bin == P0_read2.bin`), battery > 70%, SD card in **Slot 1**, and explicit approval before issuing any `ZFlashCli` write command.
   - On Z5II, always filter strictly for USB `VID_1209&PID_0001` (never touch `COM1`), always run `revert` before upgrading an active `.zplugin`, and always verify `nor-hash 0x0 0x160000 == 96372dab` immediately after `install`.

---

## 2. Step-by-Step Automated Assembly (Python 3.10+ & NumPy Only)

```bash
pip install -r requirements.txt
```

### Path 1 — Nikon Z5II C 1.20 Full Stack (Tier 1, Recommended, ZERO Keys)

1. **Verify user's golden dual-read NOR backups**:
   ```bash
   python furrykon_cli.py verify-dump \
     --p0 "<USER_P0_READ1_BIN>" \
     --p0-second "<USER_P0_READ2_BIN>"
   ```
   Must exit `0` with `bootloader_ok: true`, `stock_eg_ok: true`, `stock_754_ok: true`, `stock_rank_table_ok: true`, `dual_read_identical: true`.

2. **Build & offline-replay-verify the full golden `.zplugin`**:
   ```bash
   python furrykon_cli.py build-z5ii \
     --p0 "<USER_P0_READ1_BIN>" \
     --profile z5ii-full \
     --out-dir build/z5ii
   ```
   - `z5ii-full` (Recommended): V3.3C + `valopt_g25_35` (`0.25/0.35/0.80`) + Stage 2A + Stage 2B (Design B Top-32 + Dynamic ROI `1.5×/1.8×`) + Stage 2C `BH-02c` (native `< >` eye-switching + Role-1 sync + 3-frame anti-flicker + `OK` cancel) + `Furry`/`ケモノ` UI & icons.
   - `z5ii-full-g20_30`: Same full stack with optional max-distant-eye `0.20/0.30/0.80` rank-table.
   - `z5ii-model-only`: Zero code / zero UI edits; model + stock-BA2-safe `0.30/0.50/0.80` rank-table only.
   - Optional `--icons-dir <DIR>` allows substituting 4 user-supplied 8-bit grayscale PNGs matching Nikon's exact sizes & zlib `wbits`.

3. **Mandatory Verification Gates (Enforced Automatically)**:
   For `--profile z5ii-full` with default icons, verify ALL of the following in the JSON output:
   - `offline_replay_verified == true`
   - `touched_unit_count == 45` (every physical NOR unit strictly within `22..1431`; **0 edits** in BootLoader `0..21`, Calibration `1432..2047`, UI `Unit 239`, or shared extent `Unit 1000`)
   - `eg_result_sha256 == "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12"`
   - `matches_live_verified_golden_eg == true`

### Path 2 — Nikon Z8 C 3.11 (Tier 0, Fenestra SD Hot-Load, Zero ROM Write)

```bash
python furrykon_cli.py build-z8 \
  --stock-model "<USER_STOCK_PCNNP_754_AIRPLANE_BIN>" \
  --out-dir build/z8
```
Expected verified output:
- `build/z8/PCNNP754_FURSUIT_V3_3C.BIN` (`1,540,614 B`, SHA-256 `c51824ed32192f95378b1992b1d27604440128c16e12ad4862af17a396c535dd`).

---

## 3. Exact Verification Digests Reference

| Artifact | Bytes | Required Exact SHA-256 | Target |
| :--- | ---: | :--- | :--- |
| `pcnnp_754_fursuit_v3_3c.bin` | `1,540,736` | `7902ba5c8c3f51dd08548dff9c4c7153c0921c0b176ab46850b01f5c79f9745f` | Z5II C 1.20 (`P0 0x025F0000`) |
| `PCNNP754_FURSUIT_V3_3C.BIN` | `1,540,614` | `c51824ed32192f95378b1992b1d27604440128c16e12ad4862af17a396c535dd` | Z8 C 3.11 Fenestra SD (`slot=4, tag=754`) |
| `rank_table_754_v3_3c_designB_valopt_g25_35.bin` | `48,068` | `e3cb29170a1dafd9e69c4a845281111a3e2fbb839bcbc6e234a068b1f8b03821` | Z5II `z5ii-full` PRIMARY (`0.25/0.35/0.80`) |
| `rank_table_754_v3_3c_designB_valopt_g20_30.bin` | `48,068` | `5f1ec75fccfeb16f2205ab7972aeae4f3f297339558b904a87738dffba5cbb6b` | Z5II `z5ii-full-g20_30` (`0.20/0.30/0.80`) |
| `rank_table_754_v3_3c.bin` | `48,068` | `ec141b22776d816cae8029e32c361048704a9960c539c55b845a0ad90d2dbc96` | Z5II Stock BA2 / `z5ii-model-only` (`0.30/0.50/0.80`) |
| `z5ii-full` Result Patched EG | `79,915,381` | `01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12` | Live-verified Z5II C 1.20 Golden EG |

> **CRITICAL BA2 RULE**: Never combine `g25_35` or `g20_30` with unpatched stock BA2 firmware (`Unit 500`), or low gates will flood the stock 32-slot first-come buffer with fine candidates and starve large `175 px` heads. `furrykon_cli.py` enforces this automatically via profiles.

---

## 4. Machine-Readable Integration Contract (`JSON`)

```json
{
  "project": "FurryKON",
  "release": "V3.3C_Stage2C_BH02c_Golden",
  "slot": "754",
  "classes": {"body": 3, "head": 6, "eye": 7},
  "anchors_px": [[11, 11], [35, 35], [90, 90], [175, 175]],
  "input_spec": {"width": 384, "height": 256, "format": "RGB_planar_8bit", "gamma": "Nikon_129pt_AF_LUT_P0_04B0A834"},
  "z5ii_c120_invariants": {
    "p0_size_bytes": 134217728,
    "bootloader_crc32": "96372dab",
    "stock_eg_sha256": "d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c",
    "stock_754_sha256": "3962a9c1c2f2e0fb298cde36fa4254805d7d19495af88e732c33417c83db3c44",
    "stock_rank_table_sha256": "3f5bb2f98df106cbaa2e0a3b7e4e4a282f675774138f88bf5496c12de2919a32",
    "golden_full_eg_result_sha256": "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12",
    "safe_nor_unit_window": [22, 1431]
  }
}
```
