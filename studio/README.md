# FurryKON × FPW Studio — Nikon Z LiveView & AF Telemetry Workstation

> **Zero Firmware Modification · Zero Zadig/WinUSB Driver Swap Required · Multi-Camera Nikon WPD (`VID_04B0`)**  
> **UI Design System**: **FPW UIKIT** · Author: **折纸千野** (used with permission)

A standalone native Windows WebView2 desktop workstation that talks directly to USB-C connected Nikon Z cameras (Z5II, Z8, Z9, Zf, Z6III, Z50II, ZR, etc. — any `VID_04B0` WPD camera) via Windows WPD/MTP (`Z5iiPtpBridge.cs`). Sensor resolution (`sensor_wh`) and LiveView metadata are read dynamically from the connected camera.

## Features
- **Zero-Click Auto-Connect & In-UI Camera Switcher**: Automatically detects USB-C plug-in / camera wake, retries `StartLiveView` gracefully while the body initializes, and offers a 1-click camera selector directly inside the topbar & standby overlay whenever multiple Nikon bodies are attached (never blindly opens the first body).
- **Zero-Scroll 2-Tab Optical Workspace (FPW UIKIT)**: Keeps the live RGB/Luma histogram pinned on top while separating **Shoot & AF** (subject detection, core AF modes + expandable extended area modes) from **Trace & Debug** (AF trajectory recorder, still sampler, and PTP log) so common controls stay above the fold without scrolling.
- **High-FPS LiveView + Click-to-Focus**: Direct `0x9428` LiveViewEx streaming with sensor-space coordinate mapping (`0x9205` + `0x90C1`) and monotonic epoch-gated stream attachment.
- **AF Telemetry Trajectory Recorder**: Records `640×424` LiveView frames + `384×256` normalized AF box coordinates (`af_trace.jsonl`), automatically counts lock rate / drops / `>=18 px` L/R eye jumps, draws jump trails, and exports clean evaluation bundles to `studio/exports/` (or `$FURRYKON_EXPORT_DIR`).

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

## Recording AF Debugging Videos & Telemetry Traces（录制对焦调试视频与遥测轨迹）
No HDMI capture card or firmware modification is required:
1. **Start LiveView HUD**: Connect your Nikon camera over USB-C and launch `studio\Launch_FurryKON_Studio.vbs` (or `python studio\z5ii_fpw_studio.py`). The window displays real-time LiveView with overlaid AF boxes, subject/AF status, and RGB/Luma histogram.
2. **Record Structured AF Telemetry**: Pick your subject detection & AF-Area mode, enter a descriptive session tag (e.g., `pan_edge`, `wide_24mm`, `kiger_test`), and click **Record**. Studio saves:
   - `frames/`: Continuous `640×424` real-camera LiveView frames (real in-camera image domain);
   - `af_trace.jsonl`: Per-frame timestamps, normalized `384×256` AF box coordinates, sensor box geometry, lock/drop status, and `>=18 px` jump flags;
   - `session_summary.json` & `preview_events/`: Automated lock-rate/drop-rate/jump-rate metrics plus up to 10 annotated jump/drop preview frames with trail vectors.
3. **Export Bundle or Capture Visual Debug Video**:
   - Click **Export** to write a compact shareable/diagnostic bundle (`session_summary.json`, `af_trace.jsonl`, `preview_events/`, and up to 80 evenly-spaced raw frames) into `studio/exports/` (or `$FURRYKON_EXPORT_DIR`) for failure diagnosis or real-camera domain evaluation;
   - To produce an MP4 visual debugging video with overlaid AF boxes and telemetry HUD, simply screen-record the `FurryKON × FPW Studio` window (e.g., Windows `Win+G` or OBS) during live testing, or stitch `frames/` with `af_trace.jsonl` offline.
