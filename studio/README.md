# FurryKON × FPW Studio — Nikon Z LiveView & AF Telemetry Workstation

> **Zero Firmware Modification · Zero Zadig/WinUSB Driver Swap Required · Multi-Camera Nikon WPD (`VID_04B0`)**  
> **UI Design System**: **FPW UIKIT** · Author: **折纸千野** (used with permission)

A standalone native Windows WebView2 desktop workstation that talks directly to USB-C connected Nikon Z cameras (Z5II, Z8, Z9, Zf, Z6III, Z50II, ZR, etc. — any `VID_04B0` WPD camera) via Windows WPD/MTP (`Z5iiPtpBridge.cs`). Sensor resolution (`sensor_wh`) and LiveView metadata are read dynamically from the connected camera.

## Features
- **Zero-Click Auto-Connect & In-UI Camera Switcher**: Automatically detects USB-C plug-in / camera wake, retries `StartLiveView` gracefully while the body initializes, and offers a 1-click camera selector directly inside the topbar & standby overlay whenever multiple Nikon bodies are attached (never blindly opens the first body).
- **Zero-Scroll 2-Tab Optical Workspace (FPW UIKIT)**: Keeps the live RGB/Luma histogram pinned on top while separating **Shoot & AF** (subject detection, core AF modes + expandable extended area modes) from **Trace & Debug** (AF trajectory recorder, still sampler, and PTP log) so common controls stay above the fold without scrolling.
- **Photo focus mode** (Z5II C 1.20, `0xD061`) — `0=AF-S / 1=AF-C / 5=AF-A / 4=MF`. Unknown values leave all four buttons unselected.
- **High-FPS LiveView + Click-to-Focus**: Direct `0x9428` LiveViewEx streaming with sensor-space coordinate mapping (`0x9205` + `0x90C1`) and monotonic epoch-gated stream attachment.
- **AF Telemetry Trajectory Recorder**: Records `640×424` LiveView frames + `384×256` normalized AF box coordinates (`af_trace.jsonl`), automatically counts lock rate / drops / `>=18 px` L/R eye jumps, draws jump trails, and exports clean evaluation bundles to `studio/exports/` (or `$FURRYKON_EXPORT_DIR`). Built-in consecutive-frame byte deduplication eliminates ~55% duplicate LiveView polling frames with zero telemetry loss, with 3 selectable storage profiles:
  - **WebP Dedup (`webp_dedup`, default)**: Byte-deduplicated full-resolution `640×424` WebP (Q82, fast `method=0` with dual background encoder workers and synchronous ordered JSONL logging — live-verified 0-drop at `65–67 fps` across 3,000–5,800 frame Z5II sessions), typically ~6–9× smaller than raw JPEG sequences;
  - **Event Smart (`event_smart`)**: 0.5s keepalive + ±1.0s raw JPEG ring buffer around every jump/drop event (~15–35× smaller while keeping exact camera JPEG bytes around anomalies);
  - **Raw Dedup (`raw_dedup`)**: Byte-deduplicated original camera JPEG frames (~2.3× smaller).

## Quick Start (Windows 10 / 11)
1. Install Python dependencies:
   ```powershell
   pip install -r studio\requirements-studio.txt
   ```
2. Build the open-source C# WPD/MTP bridge locally (uses built-in Windows .NET Framework 4; **no Visual Studio or Windows SDK needed**):
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File studio\bridge\build_bridge.ps1
   ```
3. Connect your Nikon camera (`VID_04B0`) via USB-C and double-click `studio\Launch_FurryKON_Studio.vbs` (console-free native window) or run:
   ```powershell
   python studio\z5ii_fpw_studio.py
   ```
   When multiple Nikon cameras are connected simultaneously, list them and pick one explicitly:
   ```powershell
   python studio\z5ii_fpw_studio.py --list-devices
   python studio\z5ii_fpw_studio.py --device "Z 8"    # or pass USB PID, e.g. --device 0456
   ```

Run `python studio\z5ii_fpw_studio.py --demo` for an offline preview without opening a camera session. The local HTTP server binds to a system-assigned loopback port by default.

## Z5II SD Hot-Load / Observer Diag (Read-Only `0x94F0`) · Z5II SD 热切 / 观测器只读诊断

In **Trace & Debug → Z5II SD Hot-Load / Observer Diag**, click **Read** for one `FKB3` v1 (`B3`/`B3.1`) or v2 (**Stage B4-2 `FurryKON v1.4.0-sd-rw` / B4-0 `RO`**) snapshot. **Auto 2s** starts off. The camera thread serializes the read (`0x94F0`, parameter `0x464B5344`, 4,096 B sanitized projection — never dumps arbitrary memory) with LiveView and skips it during Studio video recording, AF trace recording and continuous sampling. It never changes camera control mode. Use **Read** in `--demo` to preview synthetic v2 data.

For a standalone CLI check with Studio closed (after building `studio\bridge\build_bridge.ps1` once on Windows):
```powershell
python studio\z5ii_ptp_companion.py sd-diag          # compact summary (version, state, native status, gate timing, commits/rollbacks, last event & quiet_diag)
python studio\z5ii_ptp_companion.py sd-diag --json   # full parsed JSON including all up-to-64 ring entries
```

The card shows the firmware build (`project_version` / `build_tag`), mounts, `SAFE.FLAG`, model label (`V3.3C`, `Stock`, or `Custom (skeleton OK)` for `REQ='3'`), digests, file handles, and Pool 0 free space / session minimum watermark (note: standalone `sd-diag` prints point-in-time Pool 0 free bytes, whereas Studio tracks session minimum). V3.3C and v2 stock require matching CRC32 and SHA-256. **Recent events** shows newest first. **Export JSON** saves telemetry and up to 64 events in chronological order to `studio/exports/fkb3_diag_<timestamp>.json` or `$FURRYKON_EXPORT_DIR`. Live reads append to `studio/recordings/fkb3_diag_history.jsonl`. Failed reads retain the previous snapshot with a warning; switching to a different camera resets the cached snapshot and watermark. Exclude samples with `b4.snapshot_consistent=false` (odd or mismatched sequence) or `changed_during_snapshot=true` from pass verdicts.

### Diagnostic Status & Quick Triage（常见状态与排错速查）

| State / Code | Meaning（含义） | What to do（处理方式） |
| :--- | :--- | :--- |
| **`ACTIVE (7)`** | Hot-loaded model is live in `754` (`live_754_crc32`, `commit_count`, `last_gate_us` ~142–169 ms; or Noop `same_bytes=true`, `commit=0`) | Normal operation. Eject card or insert `SAFE.FLAG` to auto-rollback to ROM. |
| **`SAFE (5)`** | Worker latched `SAFE` (after card-eject rollback, `SAFE.FLAG`, or card error) and exited for this boot | Normal fail-closed state. **Power-cycle (OFF → ON) the camera** before inserting another hot-load card. |
| **`SAFE (5)` + `0x80001001`** | Native VFS rejected `SAFE.FLAG` 8.3 lookup on a **FAT32** card in either slot | Ensure **every inserted SD card is exFAT** (or leave Slot 2 empty), then power-cycle the camera. |
| **`BUSY_IPU (17)`** | IPU quiesce gate timed out (`quiet_diag_decoded` shows exact blocking bits); worker backs off 4 polls (~2 s) | Wait for next retry or briefly stop heavy burst/menu activity; inspect `quiet_diag_decoded` in `sd-diag` / Studio. |
| **`FAULT_ISOLATED (8)`** | Post-commit unexpected `observer_gap` / 754 DMA / IPU reset or failed rollback (gate state 6, `rollback_pending=1`, `detail` bit 31 set) | **Power-cycle the camera** to restore clean ROM state. |
| **`0x2005` / `0x200F` / `0x2019`** | Firmware has no `0x94F0` endpoint / camera mode denies command / worker busy | Confirm `--with-sd-hotload` or `--with-sd-loader-ro` is installed; switch to normal shooting LiveView; wait 1 poll for `0x2019`. |

## Recording AF Debugging Videos & Telemetry Traces（录制对焦调试视频与遥测轨迹）
No HDMI capture card or firmware modification is required:
1. **Start LiveView HUD**: Connect your Nikon camera over USB-C and launch `studio\Launch_FurryKON_Studio.vbs` (or `python studio\z5ii_fpw_studio.py`). The window displays real-time LiveView with overlaid AF boxes, subject/AF status, and RGB/Luma histogram.
2. **Record Structured AF Telemetry**: Pick your subject detection & AF-Area mode, enter a descriptive session tag (e.g., `pan_edge`, `wide_24mm`, `kiger_test`), and click **Record**. Studio saves:
   - `frames/`: Continuous `640×424` real-camera LiveView frames (real in-camera image domain);
   - `af_trace.jsonl`: Per-frame timestamps, normalized `384×256` AF box coordinates, sensor box geometry, lock/drop status, and `>=18 px` jump flags;
     - For `0x9428`, Studio reads the box count at `+0x2C` and the zero-based index at `+0x2D` before filtering empty slots. This keeps an area box inserted ahead of the selected box from causing false jumps. An invalid index or empty selection falls back to the first valid box. A zero count still permits a legacy box at `+0x30`.
     - Each row retains `af_slot0_sensor_xywh`, `af_box_count`, `af_selected_idx` and the six raw bytes `lv_af_flags_29_2e` in hex. Rows with multiple valid boxes include `af_boxes_sensor_xywh` in wire order.
   - `session_summary.json` & `preview_events/`: Automated lock-rate/drop-rate/jump-rate metrics plus up to 10 annotated jump/drop preview frames with trail vectors.
     - `dropped_image_frames` reports any unique frames whose image write was dropped under extreme disk stall (telemetry rows in `af_trace.jsonl` are always written synchronously in strict `idx` order and never dropped; healthy sessions report `dropped_image_frames: 0`).
     - `jump_pairs_le_15f` counts consecutive jump pairs up to 15 frames apart. Three closely spaced jumps count as two pairs.
     - `selected_idx_nonzero_frames` counts frames in which a valid nonzero index selected a box beyond slot zero. Fallbacks are excluded.
     - `fixed_grid_jumps` counts each jump once if either sensor box measures exactly 254×286 pixels. Both diagnostics leave the original jump total unchanged.
     - `focus_mode_counts` groups frames by the latest reported mode, such as `5 (AF-A)`, `unknown(9)` or `unavailable` for missing telemetry.
3. **Export Bundle or Capture Visual Debug Video**:
   - Click **Export** to write a compact shareable/diagnostic bundle (`session_summary.json`, `af_trace.jsonl`, `preview_events/`, and up to 80 evenly-spaced raw frames) into `studio/exports/` (or `$FURRYKON_EXPORT_DIR`) for failure diagnosis or real-camera domain evaluation;
   - To produce an MP4 visual debugging video with overlaid AF boxes and telemetry HUD, simply screen-record the `FurryKON × FPW Studio` window (e.g., Windows `Win+G` or OBS) during live testing, or stitch `frames/` with `af_trace.jsonl` offline.
