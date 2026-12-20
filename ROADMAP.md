# FurryKON Roadmap

## Completed Milestones (Live-Verified on Nikon Z5II C 1.20)
- [x] **V3.3 Group C + Design B Low-Gate Curves**: Trained against Nikon's real 129-point nonlinear AF Gamma LUT & partial-head crops; zero-retrain `valopt_g25_35` / `valopt_g20_30` calibration.
- [x] **Stage 2A**: Mode-6-isolated `extent=2` (0 regression on stock `750` Vehicle) + `A+` spatial L/R eye continuity lock.
- [x] **Stage 2B-1 (IPU BA2 Design B)**: 100% Job-754-isolated Global Rank Top-32 inside the 512 KiB IPU BA2 control firmware.
- [x] **Stage 2B-2 (Native Dynamic ROI)**: Mode-6-isolated `1.5× / 1.8×` hardware Dynamic ROI zoom for ultra-distant tiny eyes (`7×7 px`).
- [x] **Stage 2C (`BH-02c`, Supersedes 744 Grafting)**: Zero-UI-edit native EVF/LCD `< >` eye-switching arrows, durable multi-selector/joystick/Wide-Fn switching, unified `Role 1` promotion, upstream 3-frame anti-flicker guard, calm `1.8× / 400 ms` auto arbiter, and native `OK` cancel sync.
- [x] **FurryKON × FPW Studio**: Driver-free Windows WPD/MTP LiveView, click-to-focus, and AF trajectory telemetry workstation (FPW UIKIT by **折纸千野**).
- [x] **Tier 0 + Tier 1 Clean-Room Release**: Unified deterministic local assembler (`furrykon_cli.py`) & AI Agent auto-merge protocol (`AGENT_MERGE_GUIDE.md`).

## Mid-to-Long-Term Research Tracks
1. **Auto-Mode Unified Subject Detection (People + Animal + Fursuit Simultaneously)** — *Highest Practical Priority*
   - Step 1: Audit the `Auto` subject-detection scheduler for a lightweight path incorporating existing IPU `754`.
   - Step 2: Offline unpacking and INT16 forward alignment for CEVA NeuPro (`NP2K` `QDATA_ANI` / `QDATA_VEH` and unused 1.5 MiB slot 3) to enable true zero-latency dual-NPU (`IPU + NeuPro`) concurrent `Auto` detection.
2. **Custom PCNNP Compiler + FPN `48×32` High-Density Eye Head** — *Highest Architectural Ceiling*
   - Leverage IPU's native `8xxx` learnable 2× upsampling and U-Net Concat primitives (observed in stock `1104`/`710`) to double spatial grid resolution (`24×16 → 48×32`, 4× anchor density), specifically targeting wide-angle `1.0×` cold-start recall on tiny fursuit heads.
3. **Extended Model & Camera Exploration**
   - Evaluate wider-angle landscape cold-start training data (V3.5/V4) alongside `valopt_g20_30`.
   - Community-contributed icon packs and multi-firmware port profiles (requires per-firmware clean-room verification).
