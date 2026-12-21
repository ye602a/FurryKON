# AGENT_MERGE_GUIDE.md — Cold-Start End-to-End Integration Protocol for AI Agents

> **Target Audience**: Any AI Coding Agent (Antigravity, Claude Code, OpenAI Codex, Cursor, etc.) reading this repository for the **first time** and asked to take a user's stock **Nikon Z5II (C 1.20)** or **Nikon Z8 (C 3.11)** all the way from zero to verified FurryKON Fursuit Subject & Eye-AF (`V3.3C` + `Z5II Stage 2A/2B/2C BH-02c`).

---

## 0. Clean-Room Boundary & What Your Agent Must Source Locally

This repository contains **0 bytes** of Nikon firmware, stock instructions, decryption keys, or pre-assembled `.zplugin` binaries. Never commit user firmware dumps (`P0_*.bin`), extracted stock binaries (`stock_eg*.bin`), or assembled `.zplugin` files to Git.

Because we cannot redistribute vendor firmware, keys, or upstream flashing binaries, **you (the user's AI Agent) should orchestrate the local acquisition of two cleanly separated pieces**:

1. **Open-Source Flashing & Card Toolchain (`AnyZcam` ecosystem, CC BY-NC-SA 4.0, 0 Nikon code/keys)**:
   - **[AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit)** ([anyz.cam](https://anyz.cam)): Free GUI app for macOS 12+ & Windows 11 — prepares the SD card (MBR + FAT32 + `SAPPLED.BIN`), shows visual service-mode entry instructions, and installs/reverts `.zplugin` files in one click.
   - **[AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore)**: Service-boot payload (`SAPPLED.BIN`) run from the SD card.
     - **Production release (`v0.2.1+`, `dev_extract=0`)**: supports `hello`, `info`, `history`, `check`, `install`, `revert`, `flash eg`. **Intentionally disables `nor-pull` / `nor-hash`.**
     - **Developer-Extract build (`dev_extract=1`)**: compiled locally on Linux/WSL2 (`Ubuntu 24.04` with `aarch64-linux-gnu-gcc`, `python3`, `python3-capstone`) via `python3 scripts/build.py --model z5ii --dev-extract`. Adds read-only `nor-pull` (full 128 MiB SPI NOR backup) and `nor-hash` (fast BootLoader CRC-32 verification).
   - **[AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli)**: Cross-platform (Windows / macOS / Linux) Go CLI (`go build -o ZFlashCli .`). Read upstream [`docs/GUIDE-PRODUCTION.md`](https://github.com/AnyZcam/ZFlashCli/blob/main/docs/GUIDE-PRODUCTION.md) and [`docs/GUIDE-DEV.md`](https://github.com/AnyZcam/ZFlashCli/blob/main/docs/GUIDE-DEV.md) for the exact SAP1 command contract.
   - **[AnyZcam/cardtool](https://github.com/AnyZcam/cardtool)**: Cross-platform Go CLI (`go build ./cmd/cardtool`) to inspect/convert an SD card to **MBR** (required by the camera's boot-card loader; GPT-only cards silently boot stock firmware!) and place `SAPPLED.BIN`.
2. **User's Own Stock Z5II C 1.20 Firmware Input (Two Clean-Room Paths)**:
   - **Path A (Recommended · Zero Nikon Decryption Keys)**: Build `AnyZcam/ZFlashCore` with `--model z5ii --dev-extract` + `ZFlashCli` + `cardtool`, guide the user to boot Z5II into SAPP mode via physical **SD Slot `[1]`**, and pull two identical 128 MiB plaintext SPI NOR backups (`P0_read1.bin` & `P0_read2.bin`) via `ZFlashCli nor-pull 0 0x08000000 --out backups/P0_read1.bin`. Then pass `--p0 backups/P0_read1.bin` to `furrykon_cli.py`. This also gives the user a permanent offline recovery backup of their exact camera!
   - **Path B (Alternative · Standalone Stock `EG` + Production `ZFlashKit`)**: If the user already lawfully obtained and locally decrypted their own official Nikon Z5II `C 1.20` `EG` binary (`79,915,381 B`, or `79,915,383 B` with 2 B CRC trailer; SHA-256 `d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c`), pass `--eg <stock_eg_c120.bin>` to `furrykon_cli.py verify-dump` and `build-z5ii`, then install the resulting `.zplugin` directly using the stock production `ZFlashKit` GUI (`https://anyz.cam`). *(Note: Path A's full NOR backup is still strongly recommended as an offline brick-recovery safety net.)*

---

## 1. Strict Preconditions & Safety Red Lines

Before executing ANY command, verify ALL of the following:

1. **Firmware Version Fence (`C 1.20` / `Ver.01.20.i0` ONLY)**:
   - Ask the user to check **Setup Menu → Firmware version** on the camera.
   - If **below `C 1.20`** (e.g., `C 1.00 / 1.01 / 1.10`): instruct the user to update to official Nikon `C 1.20` first via Nikon's standard update method.
   - If **above `C 1.20`** (future `C 1.30+`): **STOP IMMEDIATELY.** Do not attempt to patch or force-downgrade.
2. **Camera-Specific `P0_read1.bin` Calibration Tail Rule**:
   - Every Z5II body has unique factory calibration & serial data in NOR Units `1432..2047`, so the **full 128 MiB `P0_read1.bin` SHA-256 WILL DIFFER from camera to camera**.
   - Always verify with `python furrykon_cli.py verify-dump`, which checks only the camera-invariant fingerprints:
     - Size == `134,217,728` bytes (`128 MiB`)
     - BootLoader (`0x000000..0x160000`) CRC-32 == **`96372dab`**
     - Stock EG (`0x160000..0x4D96975`) SHA-256 == **`d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c`**
     - Stock `PCNNP 754` (`P0 0x025F0000`, `1,540,736 B`) SHA-256 == **`3962a9c1c2f2e0fb298cde36fa4254805d7d19495af88e732c33417c83db3c44`**
     - Stock `754` Rank-Table (`P0 0x01F7E3AC`, `48,068 B`) SHA-256 == **`3f5bb2f98df106cbaa2e0a3b7e4e4a282f675774138f88bf5496c12de2919a32`**
3. **Physical SD Slot `[1]` & MBR Partition Requirement (Live Hardware Verified)**:
   - On a real Nikon Z5II, insert the SAPP SD card into the slot **physically engraved `[1]` on the camera body** (keep Slot `[2]` empty during SAPP operations). *Note: if an older upstream table mentions "slot 2", follow physical body label `[1]` first.*
   - The card **MUST use an MBR partition table (Entry 0, FAT32)** with **exactly ONE `SAPPLED*.BIN`** in the root directory (filename `<= 60` chars; `SAPPLED.BIN` is canonical). GPT-only cards silently boot stock firmware. Use `AnyZcam/cardtool` or `ZFlashKit` to avoid manual formatting errors.
4. **Never Flash Without Explicit Human Confirmation**:
   - Build, hash-verify, and present the complete verification JSON to the user first.
   - Require the user to confirm: golden backup secured, battery > 70%, SD card in **physical Slot `[1]`**, correct serial port (`VID_1209&PID_0001` on Windows — **never touch `COM1`**; `/dev/cu.usbmodem*` on macOS; `/dev/serial/by-id/usb-1209_0001-if00` on Linux), and explicit approval before any mutating `ZFlashCli` / `ZFlashKit` write.

---

## 2. Step-by-Step Automated Workflow (Python 3.10+ & NumPy Only)

```bash
pip install -r requirements.txt
```

### Step 1 — Dump Golden Dual-Read Backup (Path A, Zero Keys, `dev_extract=1`)

Once the camera is booted into `ZFlashCore` (`dev_extract=1`) and connected via USB-C:

```bash
# Confirm model == Z5II and dev_extract == true
ZFlashCli --tty <PORT> hello
ZFlashCli --tty <PORT> ver

# Pull two full 128 MiB NOR backups (NOTE: use `nor-pull`, NOT `nor-read`!)
ZFlashCli --tty <PORT> nor-pull 0 0x08000000 --out backups/P0_read1.bin
ZFlashCli --tty <PORT> nor-pull 0 0x08000000 --out backups/P0_read2.bin
```
*(On Windows, if EP0 WinUSB is not bound on interface 2, add `--no-ep0` if required by your `ZFlashCli` version; verify flags with `ZFlashCli help`.)*

### Step 2 — Verify Stock Input (`verify-dump`)

```bash
# Path A (128 MiB P0 dual-read backup — Recommended)
python furrykon_cli.py verify-dump \
  --p0 backups/P0_read1.bin \
  --p0-second backups/P0_read2.bin

# Path B (Standalone plaintext Z5II C 1.20 stock EG binary)
python furrykon_cli.py verify-dump \
  --eg backups/stock_eg_c120.bin
```

Must exit `0` with `stock_eg_ok: true`, `stock_754_ok: true`, `stock_rank_table_ok: true` (and `bootloader_ok: true`, `dual_read_identical: true` for Path A).

**Failure Triage (`verify-dump` exits `1`)**:
- `dual_read_identical: false`: USB transfer glitch — re-seat cable/port and re-pull until identical.
- `bootloader_ok: false`: Camera is NOT on Nikon Z5II `C 1.20` — **STOP**.
- `bootloader_ok: true` but `stock_eg_ok: false`: Camera likely still has an active `.zplugin` installed. Run `ZFlashCli --tty <PORT> history`; if occupied, run `ZFlashCli --tty <PORT> revert` first, then re-pull a clean stock backup.

### Step 3 — Assemble & Offline-Replay-Verify `.zplugin` (`build-z5ii`)

```bash
# Path A (--p0) — or substitute `--eg backups/stock_eg_c120.bin` for Path B
python furrykon_cli.py build-z5ii \
  --p0 backups/P0_read1.bin \
  --profile z5ii-full \
  --out-dir build/z5ii
```

Available profiles:
- **`z5ii-full`** *(Recommended Golden)*: V3.3C + `valopt_g25_35` (`0.25/0.35/0.80`) + Stage 2A + Stage 2B (Design B Top-32 + Dynamic ROI `1.5×/1.8×`) + Stage 2C `BH-02c` (native `< >` eye switching + Role-1 sync + 3-frame anti-flicker + `OK` cancel) + `Furry`/`ケモノ` UI & 1px wolf icons.
- `z5ii-full-g20_30`: Same full stack with ultra-distant-eye `0.20/0.30/0.80` rank-table.
- `z5ii-model-only`: Zero code / zero UI edits; model + stock-BA2-safe `0.30/0.50/0.80` rank-table only.
- Optional `--icons-dir <DIR>` substitutes 4 custom 8-bit grayscale PNGs matching Nikon's exact dimensions & zlib `wbits`.

**Mandatory Verification Gates (Enforced Automatically by `furrykon_cli.py`)**:
For `--profile z5ii-full` with default icons, confirm ALL of the following in JSON output:
- `offline_replay_verified == true`
- `touched_unit_count == 45` (every physical NOR unit strictly within `22..1431`; **0 edits** in BootLoader `0..21`, Calibration `1432..2047`, UI `Unit 239`, or shared extent `Unit 1000`)
- `eg_result_sha256 == "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12"` (`matches_live_verified_golden_eg == true`)
- `plugin_sha256 == "bbd544c1cb81236ee8d43be96efe760b325f1cbac0d42a83d9c056ed5f4e9308"` (`matches_live_verified_golden_plugin == true`)

*(Optional safety prep for Path A)*: Extract a verified standalone stock EG file for emergency `flash eg` recovery:
```bash
python furrykon_cli.py extract-eg --p0 backups/P0_read1.bin --out backups/stock_eg_c120.bin
```

### Step 4 — Safe Flash, Upgrade & Revert Protocol (After Explicit User Approval)

**Option 1 (Easiest)**: Open **ZFlashKit** ([anyz.cam](https://anyz.cam)), select `build/z5ii/z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin`, click **Install** (if upgrading over an older plugin, click **Revert** first).

**Option 2 (`ZFlashCli` CLI — Windows / macOS / Linux)**:
1. **ALWAYS check `history` first** (do NOT blindly run `revert` on a clean camera with an empty history archive!):
   ```bash
   ZFlashCli --tty <PORT> history
   ```
   - If `state=empty` (clean stock camera): proceed directly to `check` + `install`.
   - If `state=present` (existing plugin installed): run `ZFlashCli --tty <PORT> revert` first, then confirm `history` returns `state=empty`.
2. **Dry-run `check` + `install`**:
   ```bash
   ZFlashCli --tty <PORT> check --upload --in build/z5ii/z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin
   ZFlashCli --tty <PORT> install z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin
   ZFlashCli --tty <PORT> history
   ```
3. **Optional BootLoader CRC-32 Spot Check (`dev_extract=1` builds only)**:
   ```bash
   ZFlashCli --tty <PORT> nor-hash 0x0 0x160000
   # Must equal 96372dab. Note: production ZFlashCore (dev_extract=0) intentionally disables nor-hash.
   ```
4. **Power-Cut / Emergency Recovery**:
   - If USB drops or power fails mid-install: **NEVER normal-boot stock firmware while EG may be torn.** Re-enter SAPP mode, run `ZFlashCli --tty <PORT> history`, and run `ZFlashCli --tty <PORT> revert` (auto-restores torn units from NAND `SCRATCH`).
   - Last-resort recovery if `SAPHIST2` was ever purged: `ZFlashCli --tty <PORT> flash eg --upload --in backups/stock_eg_c120.bin` (writes ONLY NOR EG `0x160000+`; BootLoader `0..21` and Calibration `1432..2047` remain 100% untouched).

### Step 5 — Post-Flash Camera Settings & Verification

After removing USB-C, pulling the battery for 3 seconds, and removing/renaming the SAPP SD card, power on normally and guide the user to verify:
1. Photo/Video Subject Detection menu & `i`-menu show **`Furry`** (JP: `ケモノ`) at **Row 2** with the wolf icon; People / Animal / Birds / Vehicle remain intact.
2. **Important AF Setting**: Select **`AF-C`** and **Wide-area AF / 3D-tracking / Auto-area AF** (stock **Single-point AF** does not run subject detection!). Point at a fursuit head with two visible eyes to verify the `< >` arrows and smooth L/R eye switching via multi-selector / joystick / `OK` cancel.

---

## 3. Nikon Z8 C 3.11 Path (Tier 0, Fenestra SD Hot-Load, Zero ROM Write)

Official `Z_8_0311.bin` is encrypted; Z8 users locally extract their own stock `pcnnp_754_airplane.bin` (SHA-256 `3962a9c1...c44`) using open-source [WonderLantern/nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool), then assemble the RAM hot-load binary for [WonderLantern/Fenestra](https://github.com/WonderLantern/Fenestra) / [YCX81/fenestra-z8](https://github.com/YCX81/fenestra-z8):

```bash
python furrykon_cli.py build-z8 \
  --stock-model "<USER_STOCK_PCNNP_754_AIRPLANE_BIN>" \
  --out-dir build/z8
```
Expected verified output:
- `build/z8/PCNNP754_FURSUIT_V3_3C.BIN` (`1,540,614 B`, SHA-256 `c51824ed32192f95378b1992b1d27604440128c16e12ad4862af17a396c535dd`).

---

## 4. Exact Verification Digests Reference

| Artifact | Bytes | Required Exact SHA-256 | Target |
| :--- | ---: | :--- | :--- |
| `pcnnp_754_fursuit_v3_3c.bin` | `1,540,736` | `7902ba5c8c3f51dd08548dff9c4c7153c0921c0b176ab46850b01f5c79f9745f` | Z5II C 1.20 (`P0 0x025F0000`) |
| `PCNNP754_FURSUIT_V3_3C.BIN` | `1,540,614` | `c51824ed32192f95378b1992b1d27604440128c16e12ad4862af17a396c535dd` | Z8 C 3.11 Fenestra SD (`slot=4, tag=754`) |
| `rank_table_754_v3_3c_designB_valopt_g25_35.bin` | `48,068` | `e3cb29170a1dafd9e69c4a845281111a3e2fbb839bcbc6e234a068b1f8b03821` | Z5II `z5ii-full` PRIMARY (`0.25/0.35/0.80`) |
| `rank_table_754_v3_3c_designB_valopt_g20_30.bin` | `48,068` | `5f1ec75fccfeb16f2205ab7972aeae4f3f297339558b904a87738dffba5cbb6b` | Z5II `z5ii-full-g20_30` (`0.20/0.30/0.80`) |
| `rank_table_754_v3_3c.bin` | `48,068` | `ec141b22776d816cae8029e32c361048704a9960c539c55b845a0ad90d2dbc96` | Z5II Stock BA2 / `z5ii-model-only` (`0.30/0.50/0.80`) |
| `z5ii-full` Result Patched EG | `79,915,381` | `01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12` | Live-verified Z5II C 1.20 Golden EG |
| `z5ii-full` `.zplugin` (default icons) | deterministic | `bbd544c1cb81236ee8d43be96efe760b325f1cbac0d42a83d9c056ed5f4e9308` | Live-verified SAPLUGIN v6 Package |

> **CRITICAL BA2 RULE**: Never combine `g25_35` or `g20_30` with unpatched stock BA2 firmware (`Unit 500`), or low gates will flood the stock 32-slot first-come buffer with fine candidates and starve large `175 px` heads. `furrykon_cli.py` enforces this automatically via profiles.

---

## 5. Machine-Readable Integration Contract (`JSON`)

```json
{
  "project": "FurryKON",
  "release": "v1.0.1_V3.3C_Stage2C_BH02c_Golden",
  "slot": "754",
  "classes": {"body": 3, "head": 6, "eye": 7},
  "anchors_px": [[11, 11], [35, 35], [90, 90], [175, 175]],
  "input_spec": {"width": 384, "height": 256, "format": "RGB_planar_8bit", "gamma": "Nikon_129pt_AF_LUT_P0_04B0A834"},
  "upstream_open_source_tools": {
    "zflashkit_gui": "https://github.com/AnyZcam/ZFlashKit",
    "zflashcore": "https://github.com/AnyZcam/ZFlashCore",
    "zflashcli": "https://github.com/AnyZcam/ZFlashCli",
    "cardtool": "https://github.com/AnyZcam/cardtool"
  },
  "z5ii_c120_invariants": {
    "p0_size_bytes": 134217728,
    "eg_size_bytes": 79915381,
    "physical_sapp_sd_slot_label": "1",
    "bootloader_crc32": "96372dab",
    "stock_eg_sha256": "d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c",
    "stock_754_sha256": "3962a9c1c2f2e0fb298cde36fa4254805d7d19495af88e732c33417c83db3c44",
    "stock_rank_table_sha256": "3f5bb2f98df106cbaa2e0a3b7e4e4a282f675774138f88bf5496c12de2919a32",
    "golden_full_eg_result_sha256": "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12",
    "golden_full_zplugin_sha256": "bbd544c1cb81236ee8d43be96efe760b325f1cbac0d42a83d9c056ed5f4e9308",
    "safe_nor_unit_window": [22, 1431]
  }
}
```
