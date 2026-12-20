#!/usr/bin/env python3
"""FurryKON Unified Clean-Room CLI (Tier 0 Z8 Hot-Load + Tier 1 Z5II C 1.20 Builder).

Zero PyTorch required (Python 3.10+ & NumPy only).
Zero Nikon firmware bytes or decryption keys stored in this repository.

Subcommands:
  verify-dump  Verify a user-supplied 128 MiB Nikon Z5II C 1.20 P0_read1.bin backup
               (ignores camera-specific calibration/serial tail Units 1432..2047).
  build-z8     Tier 0: Assemble Z8 C 3.11 Fenestra SD hot-load PCNNP754_FURSUIT_V3_3C.BIN
               from user-supplied stock pcnnp_754_airplane.bin (zero ROM writes).
  build-z5ii   Tier 1: End-to-end clean-room assembly + Z5II C 1.20 .zplugin build
               & full SAPLUGIN v6 offline replay verification from P0_read1.bin.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import zlib

REPO_ROOT = pathlib.Path(__file__).resolve().parent
WEIGHTS_NPZ = REPO_ROOT / "model" / "weights" / "furrykon_754_v3_3c_weights_fp16.npz"
CURVES_JSON = REPO_ROOT / "model" / "weights" / "furrykon_754_v3_3c_designB_curves.json"
DEFAULT_ICONS_DIR = REPO_ROOT / "z5ii" / "assets" / "icons"

sys.path.insert(0, str(REPO_ROOT / "z5ii"))
import build_z5ii_zplugin as z5ii_builder  # noqa: E402

GOLDEN_FULL_EG_SHA256 = "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12"


def _run_model_assembler(extra_args: list[str]) -> None:
    cmd = [sys.executable, "-m", "src.pcnnp_tools.assemble_release", "assemble", *extra_args]
    res = subprocess.run(cmd, cwd=str(REPO_ROOT / "model"), check=False)
    if res.returncode != 0:
        raise SystemExit(res.returncode)


def cmd_verify_dump(args: argparse.Namespace) -> None:
    p0_path: pathlib.Path = args.p0.resolve()
    raw = p0_path.read_bytes()
    size = len(raw)
    if size != 134_217_728:
        raise SystemExit(f"[FAIL] Expected 134,217,728 B (128 MiB), got {size:,} B")

    boot_crc = zlib.crc32(raw[: z5ii_builder.NOR_EG_BASE]) & 0xFFFFFFFF
    eg = raw[z5ii_builder.NOR_EG_BASE : z5ii_builder.NOR_EG_BASE + z5ii_builder.EG_LEN]
    eg_sha = hashlib.sha256(eg).hexdigest()
    m754_sha = hashlib.sha256(
        eg[z5ii_builder.PCNNP754_EG_OFF : z5ii_builder.PCNNP754_EG_OFF + z5ii_builder.PCNNP754_LEN]
    ).hexdigest()
    rt_sha = hashlib.sha256(
        eg[z5ii_builder.RANK754_EG_OFF : z5ii_builder.RANK754_EG_OFF + z5ii_builder.RANK754_LEN]
    ).hexdigest()

    ok_boot = boot_crc == z5ii_builder.BOOT_CRC32
    ok_eg = eg_sha == z5ii_builder.EG_STOCK_SHA256
    ok_754 = m754_sha == z5ii_builder.PCNNP754_STOCK_SHA256
    ok_rt = rt_sha == z5ii_builder.RANK754_STOCK_SHA256

    second_match = None
    if args.p0_second:
        raw2 = args.p0_second.resolve().read_bytes()
        second_match = raw == raw2

    report = {
        "file": str(p0_path),
        "size_bytes": size,
        "bootloader_crc32": f"{boot_crc:08x}",
        "bootloader_ok": ok_boot,
        "stock_eg_sha256": eg_sha,
        "stock_eg_ok": ok_eg,
        "stock_754_ok": ok_754,
        "stock_rank_table_ok": ok_rt,
        "dual_read_identical": second_match,
        "note": "Full-file P0 SHA-256 differs per camera due to per-body calibration/serial data in Units 1432..2047; only BootLoader + EG + 754 slices are required to match.",
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not (ok_boot and ok_eg and ok_754 and ok_rt) or (second_match is False):
        raise SystemExit(1)


def cmd_build_z8(args: argparse.Namespace) -> None:
    out_dir: pathlib.Path = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    _run_model_assembler([
        "--stock-model", str(args.stock_model.resolve()),
        "--weights", str(WEIGHTS_NPZ),
        "--out-dir", str(out_dir),
    ])
    print(f"\n[OK] Tier 0 Z8 C 3.11 Fenestra hot-load binary ready in: {out_dir / 'PCNNP754_FURSUIT_V3_3C.BIN'}")


def cmd_build_z5ii(args: argparse.Namespace) -> None:
    p0_path = args.p0.resolve()
    out_dir = args.out_dir.resolve()
    assembled_dir = out_dir / "assembled_model"
    assembled_dir.mkdir(parents=True, exist_ok=True)

    print("[1/2] Assembling clean-room V3.3C FP16 weights & Design B curves from your P0 dump...")
    _run_model_assembler([
        "--z5ii-p0-dump", str(p0_path),
        "--weights", str(WEIGHTS_NPZ),
        "--curves", str(CURVES_JSON),
        "--out-dir", str(assembled_dir),
    ])

    model_bin = assembled_dir / "pcnnp_754_fursuit_v3_3c.bin"
    profile = args.profile
    if profile == "z5ii-model-only":
        mode = "model-only"
        rank_bin = assembled_dir / "rank_table_754_v3_3c.bin"  # Stock BA2 safe 0.30/0.50/0.80
        stage2a = stage2b_top32 = stage2b_roi = stage2c = False
        default_name = "z5ii-fursuit-v3_3c-model-only-c120.zplugin"
    elif profile == "z5ii-full":
        mode = "full"
        rank_bin = assembled_dir / "rank_table_754_v3_3c_designB_valopt_g25_35.bin"
        stage2a = stage2b_top32 = stage2b_roi = stage2c = True
        default_name = "z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin"
    elif profile == "z5ii-full-g20_30":
        mode = "full"
        rank_bin = assembled_dir / "rank_table_754_v3_3c_designB_valopt_g20_30.bin"
        stage2a = stage2b_top32 = stage2b_roi = stage2c = True
        default_name = "z5ii-fursuit-v3_3c-stage2c-bh02c-g20_30-c120.zplugin"
    else:
        raise ValueError(f"Unknown profile: {profile}")

    out_plugin = args.out.resolve() if args.out else (out_dir / default_name)
    print(f"[2/2] Building & offline-verifying SAPLUGIN v6 ({profile}) -> {out_plugin.name} ...")
    summary = z5ii_builder.build_zplugin(
        p0_path=p0_path,
        mode=mode,
        out_path=out_plugin,
        model_path=model_bin,
        rank_table_path=rank_bin,
        icons_dir=args.icons_dir.resolve(),
        stage2a=stage2a,
        stage2b_top32=stage2b_top32,
        stage2b_roi=stage2b_roi,
        stage2c_bh02c=stage2c,
    )
    if profile == "z5ii-full" and args.icons_dir.resolve() == DEFAULT_ICONS_DIR.resolve():
        assert summary["eg_result_sha256"] == GOLDEN_FULL_EG_SHA256, (
            f"Golden EG SHA-256 mismatch: {summary['eg_result_sha256']} != {GOLDEN_FULL_EG_SHA256}"
        )
        summary["matches_live_verified_golden_eg"] = True

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("\n[DONE] Offline SAPLUGIN v6 replay PASSED. No camera NOR was modified.")
    print("       Next step: Review docs/03_z5ii_backup_build_flash_guide.md or hand AGENT_MERGE_GUIDE.md to your AI Agent.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify-dump", help="Verify your 128 MiB Z5II C 1.20 P0_read1.bin backup")
    p_ver.add_argument("--p0", type=pathlib.Path, required=True, help="Path to P0_read1.bin")
    p_ver.add_argument("--p0-second", type=pathlib.Path, default=None, help="Optional P0_read2.bin to verify dual-read byte equality")
    p_ver.set_defaults(func=cmd_verify_dump)

    p_z8 = sub.add_parser("build-z8", help="Tier 0: Build Z8 C 3.11 Fenestra SD hot-load binary (zero ROM writes)")
    p_z8.add_argument("--stock-model", type=pathlib.Path, required=True, help="Path to your extracted stock pcnnp_754_airplane.bin")
    p_z8.add_argument("--out-dir", type=pathlib.Path, default=pathlib.Path("build/z8"), help="Output directory")
    p_z8.set_defaults(func=cmd_build_z8)

    p_z5 = sub.add_parser("build-z5ii", help="Tier 1: End-to-end clean-room Z5II C 1.20 .zplugin assembly & verification")
    p_z5.add_argument("--p0", type=pathlib.Path, required=True, help="Path to your own 128 MiB Z5II C 1.20 P0_read1.bin")
    p_z5.add_argument(
        "--profile",
        choices=["z5ii-full", "z5ii-full-g20_30", "z5ii-model-only"],
        default="z5ii-full",
        help="z5ii-full (Recommended: V3.3C + Stage 2A/2B/2C BH-02c + UI), z5ii-full-g20_30 (max distant eye), or z5ii-model-only (0 code/UI edits)",
    )
    p_z5.add_argument("--icons-dir", type=pathlib.Path, default=DEFAULT_ICONS_DIR, help="Optional custom 4-PNG icons directory")
    p_z5.add_argument("--out-dir", type=pathlib.Path, default=pathlib.Path("build/z5ii"), help="Build output directory")
    p_z5.add_argument("--out", type=pathlib.Path, default=None, help="Optional explicit output .zplugin path")
    p_z5.set_defaults(func=cmd_build_z5ii)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
