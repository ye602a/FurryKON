# FurryKON × FPW Studio — Nikon Z LiveView & AF Telemetry Workstation

> **Zero Firmware Modification · Zero Zadig/WinUSB Driver Swap Required · Multi-Camera Nikon WPD (`VID_04B0`)**  
> **UI Design System**: **FPW UIKIT** · Author: **折纸千野** (used with permission)

A standalone native Windows WebView2 desktop workstation that talks directly to USB-C connected Nikon Z cameras (Z5II, Z8, Z9, Zf, Z6III, Z50II, ZR, etc. — any `VID_04B0` WPD camera) via Windows WPD/MTP (`Z5iiPtpBridge.cs`). Sensor resolution (`sensor_wh`) and LiveView metadata are read dynamically from the connected camera.

## Features
- **High-FPS LiveView + Live Histogram**: Direct `0x9428` LiveViewEx streaming with real-time RGB/Luma histogram.
- **Native Subject Detection & AF-Area Control**: One-click switching for `0x0001D005/0x0001D006` (including `Furry` slot `6`) and `0xD05D` AF-Area modes, plus `AF-S / AF-C / MF`.
- **Click-to-Focus**: Accurate `6048×4032` sensor coordinate mapping (`0x9205` + `0x90C1`).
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
