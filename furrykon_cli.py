#!/usr/bin/env python3
"""FurryKON Unified Clean-Room CLI (Z8M1 offline and Z5II / Z8 plugin builders).

Zero PyTorch required (Python 3.10+ & NumPy only).
Zero Nikon firmware bytes or decryption keys stored in this repository.

Subcommands:
  probe-expeed7  Inspect local EXPEED 7 P0 reads or a standalone EG and print shareable JSON.
  verify-dump  Verify a user-supplied 128 MiB Nikon Z5II C 1.20 P0_read1.bin backup
               via B+ layered gates (hard EG SHA-256 + anchor unit hashes + BootLoader
               code/DRAM-parameter inspection; ignores per-body Unit 14 DRAM training save
               and calibration tail Units 1432..2047) or a standalone plaintext stock EG (--eg).
  extract-eg   Extract and SHA-256-verify the stock 79,915,381 B EG slice from your
               P0_read1.bin for emergency ZFlashCli `flash eg` recovery (never
               touches BootLoader Units 0..21 or calibration tail Units 1432..2047).
  build-model  Tier 0: Assemble cross-camera EXPEED 7 PCNNP 754 & Z8M1 offline
               PCNNP754_FURSUIT_V3_3C.BIN from user-supplied stock pcnnp_754_airplane.bin
               (alias: build-z8; zero ROM writes).
  build-z5ii   Tier 1: End-to-end clean-room Z5II C 1.20 .zplugin build (stock or
               stackable/relocatable with --stack-zplugin / --base-eg) & full
               SAPLUGIN v6 offline replay verification from --p0 or --eg.
  build-z8-plugin  Stackable Z8 C 3.11 model, rank, BA2, AF hooks and UI.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import ntpath
import os
import pathlib
import sys
import tempfile

REPO_ROOT = pathlib.Path(__file__).resolve().parent
WEIGHTS_NPZ = REPO_ROOT / "model" / "weights" / "furrykon_754_v3_3c_weights_fp16.npz"
CURVES_JSON = REPO_ROOT / "model" / "weights" / "furrykon_754_v3_3c_designB_curves.json"
DEFAULT_ICONS_DIR = REPO_ROOT / "z5ii" / "assets" / "icons"

sys.path.insert(0, str(REPO_ROOT / "z5ii"))
import build_z5ii_zplugin as z5ii_builder  # noqa: E402
from z8 import build_z8_zplugin as z8_builder  # noqa: E402

from pcnnp_tools.outputs import OutputBatch, check_outputs  # noqa: E402
from pcnnp_tools.expeed7_probe import EXPEED7_NOR_PROFILES, probe  # noqa: E402

GOLDEN_FULL_EG_SHA256, GOLDEN_FULL_PLUGIN_SHA256 = z5ii_builder.RELEASE_DIGESTS["z5ii-full"]


def _model_args(out_dir, *, stock=None, p0=None, eg=None, allow_compatible_header=False,
                weights=WEIGHTS_NPZ, weights_sha256=None):
    return argparse.Namespace(stock_model=stock, z5ii_p0_dump=p0, z5ii_eg=eg,
                              weights=weights, weights_sha256=weights_sha256, curves=None if stock else CURVES_JSON,
                              stock_rank_table=None, allow_compatible_header=allow_compatible_header,
                              out_dir=out_dir)


def _triage_verify(
    *,
    ok_eg: bool,
    boot_info: dict | None,
    same_file_dual: bool,
    second_match: bool | None,
    src_kind: str,
) -> str | None:
    if same_file_dual:
        return (
            "Invalid dual-read check: --p0 and --p0-second point to the EXACT SAME file. "
            "Pull two separate 128 MiB backups (P0_read1.bin and P0_read2.bin) over USB before proceeding."
        )
    if second_match is False:
        return (
            "Dual-read mismatch (P0_read1 != P0_read2): USB serial transfer error or unstable cable/port. "
            "Do NOT proceed; re-seat USB-C cable and pull two identical backups before building."
        )
    if not ok_eg:
        return (
            "Stock EG SHA-256 mismatch. Stop all writes. Check firmware version, backup integrity and "
            "plugin history. A known BootLoader alone does not establish the cause."
        )
    if boot_info is not None and boot_info["boot_warnings"]:
        return (
            "Stock Z5II C 1.20 EG matches 100% (offline build is safe), BUT BootLoader Units 0..21 differ from the "
            "reference layout (" + "; ".join(boot_info["boot_warnings"]) + "). "
            "Do NOT auto-flash without human/community review; record `bootloader_full_crc32` as your per-camera baseline."
        )
    if src_kind == "standalone_eg":
        return "Offline assembly only. Target device identity and BootLoader were not checked."
    if src_kind == "p0_128mib" and second_match is None:
        return (
            "Single-file P0 verification passed for offline diagnostics, but dual-read (--p0-second) was not supplied. "
            "Before flashing any real camera, pull two independent backups and verify with --p0-second."
        )
    return None


def cmd_verify_dump(args: argparse.Namespace) -> None:
    boot_info: dict | None = None
    same_file_dual = False
    second_match: bool | None = None

    if args.p0 is not None:
        p0_path: pathlib.Path = args.p0.resolve()
        raw = p0_path.read_bytes()
        size = len(raw)
        if size != 134_217_728:
            raise SystemExit(f"[FAIL] Expected 134,217,728 B (128 MiB), got {size:,} B")

        boot_info = z5ii_builder.inspect_p0_bootloader(raw)
        eg = raw[z5ii_builder.NOR_EG_BASE : z5ii_builder.NOR_EG_BASE + z5ii_builder.EG_LEN]
        if args.p0_second is not None:
            p0_second_path = args.p0_second.resolve()
            if p0_second_path.exists() and os.path.samefile(p0_path, p0_second_path):
                same_file_dual = True
                second_match = False
            else:
                raw2 = p0_second_path.read_bytes()
                second_match = raw == raw2
        src_kind = "p0_128mib"
        src_file = str(p0_path)
    else:
        eg_path: pathlib.Path = args.eg.resolve()
        raw = eg_path.read_bytes()
        size = len(raw)
        if size == z5ii_builder.EG_LEN + 2:
            eg = raw[: z5ii_builder.EG_LEN]
        elif size == z5ii_builder.EG_LEN:
            eg = raw
        else:
            raise SystemExit(
                f"[FAIL] Expected {z5ii_builder.EG_LEN:,} B (or +2 B unverified trailer) stock Z5II C 1.20 EG, got {size:,} B"
            )
        src_kind = "standalone_eg"
        src_file = str(eg_path)

    eg_sha = hashlib.sha256(eg).hexdigest()
    m754_sha = hashlib.sha256(
        eg[z5ii_builder.PCNNP754_EG_OFF : z5ii_builder.PCNNP754_EG_OFF + z5ii_builder.PCNNP754_LEN]
    ).hexdigest()
    rt_sha = hashlib.sha256(
        eg[z5ii_builder.RANK754_EG_OFF : z5ii_builder.RANK754_EG_OFF + z5ii_builder.RANK754_LEN]
    ).hexdigest()

    ok_eg = eg_sha == z5ii_builder.EG_STOCK_SHA256
    ok_754 = m754_sha == z5ii_builder.PCNNP754_STOCK_SHA256
    ok_rt = rt_sha == z5ii_builder.RANK754_STOCK_SHA256
    anchor_units_ok = all(
        z5ii_builder._unit_sha256(eg, u) == exp for u, exp in z5ii_builder.STOCK_UNIT_SHA256.items()
    )

    hard_ok = ok_eg and ok_754 and ok_rt and anchor_units_ok and (not same_file_dual) and (second_match is not False)
    boot_layout_ok = None if boot_info is None else bool(boot_info["bootloader_layout_verified"])
    ready_for_auto_flash = hard_ok and boot_layout_ok is True and second_match is True

    hint = _triage_verify(
        ok_eg=ok_eg,
        boot_info=boot_info,
        same_file_dual=same_file_dual,
        second_match=second_match,
        src_kind=src_kind,
    )

    report: dict = {
        "input_kind": src_kind,
        "file": src_file,
        "size_bytes": size,
        "stock_eg_sha256": eg_sha,
        "stock_eg_ok": ok_eg,
        "stock_754_ok": ok_754,
        "stock_rank_table_ok": ok_rt,
        "stock_anchor_units_ok": anchor_units_ok,
        "dual_read_identical": second_match,
        "dual_read_same_file_rejected": same_file_dual,
        "offline_build_allowed": hard_ok,
        "device_identity_verified": False,  # An offline file cannot attest a connected camera.
        "bootloader_verified": boot_layout_ok,
        "trailer_stripped": src_kind == "standalone_eg" and size == z5ii_builder.EG_LEN + 2,
        "trailer_verified": False,
        "ready_for_auto_flash": ready_for_auto_flash,
    }
    if boot_info is not None:
        report.update({
            "bootloader_full_crc32": boot_info["bootloader_full_crc32"],
            "bootloader_code_crc32": boot_info["bootloader_code_crc32"],
            "bootloader_code_sha256": boot_info["bootloader_code_sha256"],
            "bootloader_code_known": boot_info["bootloader_code_known"],
            "boot_u14_crc32": boot_info["boot_u14_crc32"],
            "boot_u14_payload_bytes": boot_info["boot_u14_payload_bytes"],
            "boot_params_layout_ok": boot_info["boot_params_layout_ok"],
            "boot_u15_erased": boot_info["boot_u15_erased"],
            "boot_reserved_erased": boot_info["boot_reserved_erased"],
            "bootloader_ok": boot_info["bootloader_layout_verified"],
            "boot_warnings": boot_info["boot_warnings"],
        })
    report["triage_hint"] = hint
    report["note"] = (
        "Full P0 SHA-256 and full 0x0..0x160000 BootLoader CRC-32 may vary per camera due to per-body DRAM training "
        "parameters in Unit 14 (SAVE..ENDM) and calibration/serial tail in Units 1432..2047. "
        "Record `bootloader_full_crc32` as YOUR camera's own before/after `nor-hash 0x0 0x160000` baseline."
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not hard_ok:
        raise SystemExit(1)


def _windows_path_key(path: pathlib.PurePath) -> pathlib.PureWindowsPath:
    """Compare DOS, UNC and extended-length spellings in one namespace."""
    value = ntpath.normcase(ntpath.normpath(path))
    if value.startswith("\\\\?\\unc\\"):
        value = "\\\\" + value[8:]
    else:
        value = value.removeprefix("\\\\?\\")
    return pathlib.PureWindowsPath(value)


def _is_repo_output(path: pathlib.Path) -> bool:
    resolved = path.resolve()
    if os.name == "nt":
        root = _windows_path_key(REPO_ROOT)
        if any(_windows_path_key(p).is_relative_to(root) for p in (path.absolute(), resolved)):
            return True
    elif resolved.is_relative_to(REPO_ROOT):
        return True
    # A drive alias or junction may still have a different canonical spelling.
    # Compare identities up to the volume root, including for new directories.
    for ancestor in (resolved, *resolved.parents):
        try:
            if os.path.samefile(ancestor, REPO_ROOT):
                return True
        except FileNotFoundError:
            continue
    return False


def cmd_probe_expeed7(args: argparse.Namespace) -> None:
    inputs = [args.p0, args.p0_second, args.eg]
    outputs = [p for p in (args.out_report, args.out_eg, args.out_stock_754) if p is not None]
    try:
        if any(_is_repo_output(path) for path in outputs):
            raise ValueError("All probe outputs must be outside the repository")
        check_outputs(inputs, outputs)
        report, data, full_crc = probe(args.model, p0=args.p0, p0_second=args.p0_second, eg=args.eg)
        profile = EXPEED7_NOR_PROFILES[args.model]
        if args.out_eg and len(data) > profile.eg_max_end - profile.eg_base:
            raise ValueError("Cannot export a standalone EG exceeding the safe window")
        encoded = json.dumps(report, indent=2, allow_nan=False) + "\n"
        with OutputBatch(inputs) as batch:
            if args.out_stock_754:
                matches = [c for c in report["pcnnp_containers"] if c["compatible_with_v33c_weights"]]
                if len(matches) != 1:
                    raise ValueError(f"Expected one compatible PCNNP 754, found {len(matches)}")
                offset = int(matches[0]["eg_offset_hex"], 16)
                batch.stage(args.out_stock_754).write_bytes(data[offset:offset + matches[0]["total_bytes"]])
            if args.out_eg:
                batch.stage(args.out_eg).write_bytes(data)
            if args.out_report:
                batch.stage(args.out_report).write_bytes(encoded.encode("utf-8"))
            batch.publish()
    except (OSError, ValueError) as exc:
        raise SystemExit(f"probe-expeed7: {exc}") from None
    if full_crc is not None:
        print(f"local_only_do_not_share_raw_dump: bootloader_full_crc32={full_crc}", file=sys.stderr)
    sys.stdout.write(encoded)


def cmd_extract_eg(args: argparse.Namespace) -> None:
    p0_path: pathlib.Path = args.p0.resolve()
    out_path = args.out.absolute()
    eg, boot_info = z5ii_builder.load_stock_eg_with_report(p0_path)
    with OutputBatch([p0_path]) as batch:
        batch.stage(out_path).write_bytes(eg)
        batch.publish()
    report = {
        "source_p0": str(p0_path),
        "output_eg": str(out_path),
        "bytes": len(eg),
        "sha256": hashlib.sha256(eg).hexdigest(),
        "verified_stock_z5ii_c120_eg": True,
        "bootloader_full_crc32": boot_info["bootloader_full_crc32"],
        "bootloader_code_crc32": boot_info["bootloader_code_crc32"],
        "bootloader_code_known": boot_info["bootloader_code_known"],
        "boot_warnings": boot_info["boot_warnings"],
        "usage_note": (
            "Emergency recovery input for `ZFlashCli flash eg --upload --in <this_file>`. "
            "Successful flash clears NAND revert history. NOR writes cover only EG (0x160000+); BootLoader Units 0..21 and Calibration Units 1432..2047 remain untouched."
        ),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


def cmd_build_model(args: argparse.Namespace) -> None:
    from pcnnp_tools.assemble_release import cmd_assemble

    out_dir = args.out_dir.resolve()
    cmd_assemble(
        _model_args(
            out_dir,
            stock=args.stock_model.resolve(),
            weights=getattr(args, "weights", WEIGHTS_NPZ),
            weights_sha256=getattr(args, "weights_sha256", None),
            allow_compatible_header=bool(getattr(args, "allow_compatible_header", False)),
        )
    )
    print(f"[OK] Cross-camera PCNNP 754 / Z8M1 offline assembly complete in {out_dir}. Compatible runtime required for target body.")


cmd_build_z8 = cmd_build_model


def cmd_build_z5ii(args: argparse.Namespace) -> None:
    from pcnnp_tools.assemble_release import assemble, assembly_inputs

    p0_path = args.p0.resolve() if args.p0 else None
    eg_path = args.eg.resolve() if args.eg else None
    out_dir = args.out_dir.resolve()
    assembled_dir = out_dir / "assembled_model"
    model_bin = assembled_dir / "pcnnp_754_fursuit_v3_3c.bin"
    profile = args.profile
    if profile == "z5ii-model-only":
        mode = "model-only"
        default_name = "z5ii-fursuit-v3_3c-model-only-c120.zplugin"
    elif profile in ("z5ii-full", "z5ii-bh02c"):
        mode = "full"
        stage = "stage2c-bh02c" if profile == "z5ii-bh02c" else "stage2d-bh02d"
        default_name = f"z5ii-fursuit-v3_3c-{stage}-c120.zplugin"
    elif profile == "z5ii-full-g20_30":
        mode = "full"
        default_name = "z5ii-fursuit-v3_3c-stage2d-bh02d-g20_30-c120.zplugin"
    else:
        raise ValueError(f"Unknown profile: {profile}")

    rank_bin = assembled_dir / z5ii_builder.rank_filename(profile, args.no_ba2)
    if args.stack_zplugin or args.base_eg or args.no_ui or args.no_ba2 or args.no_af_hooks:
        default_name = f"{profile}-custom-c120.zplugin"
    if args.with_sd_loader_b41:
        default_name = default_name.replace(".zplugin", "-sd-b41.zplugin")
    elif args.with_sd_loader_ro:
        default_name = default_name.replace(".zplugin", "-sd-ro-b2.zplugin")
    out_plugin = args.out.absolute() if args.out else (out_dir / default_name)
    model_args = _model_args(assembled_dir, p0=p0_path, eg=eg_path)
    inputs = assembly_inputs(model_args) + [args.stack_zplugin, args.base_eg]
    if mode != "model-only" and not args.no_ui:
        inputs.extend(args.icons_dir / x[2] for x in z5ii_builder.ICON_SPECS)
    check_outputs(inputs, [out_plugin, out_plugin.with_suffix(".zplugin.json")])
    print("[0/2] Checking stock C 1.20 image...")
    if p0_path:
        res = z5ii_builder.load_stock_eg_with_report(p0_path)
        stock_eg = res[0] if isinstance(res, tuple) and res else None
    else:
        stock_eg = z5ii_builder.load_stock_eg_file(eg_path)
    stages = z5ii_builder.release_stages(profile)
    if (args.stack_zplugin or args.base_eg) and isinstance(stock_eg, (bytes, bytearray)):
        print("[0/2] Pre-checking third-party base & target conflicts...")
        pre_base, _ = z5ii_builder.load_base(stock_eg, args.stack_zplugin, args.base_eg)
        z5ii_builder.guard_targets(
            stock_eg,
            pre_base,
            ui=(mode != "model-only" and not args.no_ui),
            model=True,
            rank=True,
            stage2a=stages["stage2a"] and not args.no_af_hooks,
            stage2b_top32=stages["stage2b_top32"] and not args.no_ba2,
            stage2b_roi=stages["stage2b_roi"] and not args.no_af_hooks,
            stage2c_bh02c=stages["stage2c_bh02c"] and not args.no_af_hooks,
            stage2d_bh02d=stages["stage2d_bh02d"] and not args.no_af_hooks,
            with_sd_loader_ro=args.with_sd_loader_ro,
            with_sd_loader_b41=args.with_sd_loader_b41,
        )
    with OutputBatch(inputs) as batch:
        print("[1/2] Staging model and rank tables...")
        assemble(model_args, batch)
        print(f"[2/2] Building & verifying {profile} -> {out_plugin.name} ...")
        summary = z5ii_builder.build_zplugin(
            p0_path=p0_path, eg_path=eg_path, mode=mode, out_path=out_plugin,
            model_path=batch.files[model_bin], rank_table_path=batch.files[rank_bin],
            icons_dir=args.icons_dir.resolve(), profile=profile, batch=batch,
            **z5ii_builder.stack_options(args), **stages,
        )
        batch.publish()

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("\n[DONE] Offline SAPLUGIN v6 replay PASSED. No camera NOR was modified.")
    if summary.get("plugin_sha256"):
        status = "LIVE-VERIFIED GOLDEN" if summary.get("matches_live_verified_golden_plugin") else "NON-GOLDEN (offline-verified only)"
        print(f"       Output : {out_plugin} ({summary.get('plugin_bytes', 0):,} B, sha256={summary['plugin_sha256'][:16]}...) [{status}]")
        if summary.get("stacked") or summary.get("skipped_modules"):
            moved = [
                f"{k}:{v['preferred_va']}->{v['cave_va']}"
                for k, v in (summary.get("relocated_caves") or {}).items()
                if v.get("cave_va") != v.get("preferred_va")
            ]
            bss = summary.get("bss_allocation") or {}
            bss_desc = f"{bss.get('bss_allocation_mode')}@{bss.get('page_va')}" if bss else "none"
            print(
                f"       Compose: source={summary.get('stack_source') or 'stock'}"
                + (f" ({summary.get('stack_input_name')})" if summary.get("stack_input_name") else "")
                + f", units(3p={len(summary.get('third_party_touched_phys_nor_units') or [])}, "
                + f"fk={len(summary.get('furrykon_touched_phys_nor_units') or [])}, "
                + f"total={summary.get('touched_unit_count')}), "
                + f"skipped={summary.get('skipped_modules') or []}, "
                + f"caves={' '.join(moved) if moved else 'preferred'}, bss={bss_desc}"
            )
        if "ui" in (summary.get("skipped_modules") or []) or profile == "z5ii-model-only":
            print("       UI Note: UI edits skipped; slot 754 keeps stock Airplane (or third-party) menu label & icon (no Furry/wolf icon).")
        if args.with_sd_loader_b41:
            print("       Experimental B4-1 gated write for offline/QEMU use only. Do not flash.")
        elif args.with_sd_loader_ro:
            print("       Experimental B2 observer for offline/QEMU use only. Do not flash.")
        else:
            print("       Next step: Review docs/03_z5ii_backup_build_flash_guide.md or hand AGENT_MERGE_GUIDE.md to your AI Agent.")


def cmd_build_z8_plugin(args: argparse.Namespace) -> None:
    from pcnnp_tools.assemble_release import assemble

    profile = args.profile or "z8-full"
    icons_dir = args.icons_dir or z8_builder.DEFAULT_ICONS_DIR
    out_dir = args.out_dir or pathlib.Path("build/z8")
    ui, ba2, af = z8_builder.check_options(profile, args.no_ui, args.no_ba2, args.no_af_hooks)
    custom = args.stack_zplugin or args.base_eg or args.no_ui or args.no_ba2 or args.no_af_hooks
    name = f"{profile}{'-custom' if custom else ''}-c311.zplugin"
    out = (args.out or out_dir / name).absolute()
    inputs = [args.p0, args.eg, args.stack_zplugin, args.base_eg, WEIGHTS_NPZ, CURVES_JSON,
              z8_builder.MANIFEST_PATH]
    if ui:
        inputs.extend(icons_dir / i["filename"] for i in z8_builder.LAYERS["ui_icons"]["icons"])
    check_outputs(inputs, [out, out.with_suffix(".zplugin.json")])
    print("[0/2] Checking Z8 C 3.11 stock MAIN and stack targets...")
    stock = z8_builder.load_stock_eg(p0_path=args.p0, eg_path=args.eg)
    base, provenance = z8_builder.load_base(stock, args.stack_zplugin, args.base_eg)
    z8_builder.guard_targets(base, ui=ui, ba2=ba2)
    if af:
        z8_builder.plan_af(stock, base)

    # The shared assembler's EG/P0 options use Z5II offsets. Stage only the
    # verified Z8 templates, keeping all intermediate binaries private.
    with tempfile.TemporaryDirectory() as tmp, OutputBatch(inputs) as batch:
        print("[1/2] Staging Z8 model and rank tables...")
        stage = pathlib.Path(tmp)
        model_args = _model_args(stage, stock=stage / "model.bin")
        model_args.stock_rank_table = stage / "rank.bin"
        model_args.curves = CURVES_JSON
        for path, key in ((model_args.stock_model, "model_754"), (model_args.stock_rank_table, "rank_table_754")):
            path.write_bytes(stock[z8_builder._span(z8_builder.LAYERS[key])])
        with OutputBatch([model_args.stock_model, model_args.stock_rank_table, WEIGHTS_NPZ, CURVES_JSON]) as assembly:
            assemble(model_args, assembly)
            print(f"[2/2] Building and verifying {profile}...")
            summary = z8_builder.build_zplugin(
                stock=stock, base=base, provenance=provenance, out_path=out, batch=batch,
                model_path=assembly.files[stage / "pcnnp_754_fursuit_v3_3c.bin"],
                rank_table_path=assembly.files[stage / z8_builder.rank_filename(profile, args.no_ba2)],
                profile=profile, icons_dir=icons_dir, no_ui=args.no_ui, no_ba2=args.no_ba2,
                no_af_hooks=args.no_af_hooks,
            )
            batch.publish()
    print("[DONE] Offline SAPLUGIN v6 replay passed. Z8 hardware unverified.")
    print(f"       Output: {out} ({summary['plugin_bytes']:,} B, sha256={summary['plugin_sha256']})")
    print(f"       Compose: {summary['stack_source'] or 'stock'}, "
          f"units(3p={len(summary['third_party_touched_phys_nor_units'])}, "
          f"fk={len(summary['furrykon_touched_phys_nor_units'])}, total={summary['touched_unit_count']}), "
          f"skipped={summary['skipped_modules']}")
    if not ui:
        print("       UI Note: Slot 754 keeps the stock Airplane or third-party label and icon.")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_probe = sub.add_parser("probe-expeed7", help="Inspect local EXPEED 7 backups and print shareable JSON")
    p_probe.add_argument("--model", required=True, choices=tuple(EXPEED7_NOR_PROFILES), action=z5ii_builder.StoreOnce)
    probe_src = p_probe.add_mutually_exclusive_group(required=True)
    probe_src.add_argument("--p0", type=pathlib.Path, action=z5ii_builder.StoreOnce, help="First 128 MiB P0 read")
    probe_src.add_argument("--eg", type=pathlib.Path, action=z5ii_builder.StoreOnce, help="Already isolated plaintext EG")
    p_probe.add_argument("--p0-second", type=pathlib.Path, action=z5ii_builder.StoreOnce, help="Independent second P0 read")
    p_probe.add_argument("--out-eg", type=pathlib.Path, help="Private EG outside this repository")
    p_probe.add_argument("--out-stock-754", type=pathlib.Path, help="Unique compatible model, private and outside this repository")
    p_probe.add_argument("--out-report", type=pathlib.Path, help="Shareable JSON outside this repository")
    p_probe.set_defaults(func=cmd_probe_expeed7)

    p_ver = sub.add_parser("verify-dump", help="Verify your 128 MiB Z5II C 1.20 P0_read1.bin backup or standalone stock EG")
    ver_src = p_ver.add_mutually_exclusive_group(required=True)
    ver_src.add_argument("--p0", type=pathlib.Path, action=z5ii_builder.StoreOnce, default=None, help="Path to 128 MiB P0_read1.bin")
    ver_src.add_argument("--eg", type=pathlib.Path, action=z5ii_builder.StoreOnce, default=None, help="Path to standalone plaintext Z5II C 1.20 stock EG (79,915,381 B or +2 B unverified)")
    p_ver.add_argument("--p0-second", type=pathlib.Path, action=z5ii_builder.StoreOnce, default=None, help="Second independent P0_read2.bin to verify dual-read byte equality (with --p0)")
    p_ver.set_defaults(func=cmd_verify_dump)

    p_ext = sub.add_parser("extract-eg", help="Extract SHA-256-verified 79,915,381 B stock EG slice from P0_read1.bin for emergency recovery")
    p_ext.add_argument("--p0", type=pathlib.Path, action=z5ii_builder.StoreOnce, required=True, help="Path to verified 128 MiB Z5II C 1.20 P0_read1.bin")
    p_ext.add_argument("--out", type=pathlib.Path, required=True, help="Output stock EG file path (e.g., backups/stock_eg_c120.bin)")
    p_ext.set_defaults(func=cmd_extract_eg)

    p_mod = sub.add_parser(
        "build-model",
        aliases=["build-z8"],
        help="Tier 0 (Cross-Camera EXPEED 7): Assemble PCNNP 754 & Z8M1 offline binaries from any compatible stock 754 template (zero ROM writes)",
    )
    p_mod.add_argument("--stock-model", type=pathlib.Path, required=True, help="Path to your extracted stock pcnnp_754_airplane.bin")
    p_mod.add_argument("--weights", type=pathlib.Path, default=WEIGHTS_NPZ, help="Clean-room PCNNP 754 FP16 .npz (default: bundled V3.3C)")
    p_mod.add_argument("--weights-sha256", help="Independently published SHA-256 of the .npz (64 hex digits)")
    p_mod.add_argument("--allow-compatible-header", action="store_true", help="Allow other EXPEED 7 bodies whose 176 B header differs if the 5,681-command immutable skeleton matches 100%%")
    p_mod.add_argument("--out-dir", type=pathlib.Path, default=pathlib.Path("build/model"), help="Output directory")
    p_mod.set_defaults(func=cmd_build_model)

    p_z5 = sub.add_parser("build-z5ii", help="Tier 1: End-to-end clean-room Z5II C 1.20 .zplugin assembly & verification")
    z5_src = p_z5.add_mutually_exclusive_group(required=True)
    z5_src.add_argument("--p0", type=pathlib.Path, action=z5ii_builder.StoreOnce, default=None, help="Path to your own 128 MiB Z5II C 1.20 P0_read1.bin (recommended, zero keys)")
    z5_src.add_argument("--eg", type=pathlib.Path, action=z5ii_builder.StoreOnce, default=None, help="Path to standalone plaintext Z5II C 1.20 stock EG (79,915,381 B or +2 B unverified)")
    p_z5.add_argument(
        "--profile",
        choices=z5ii_builder.RELEASE_DIGESTS,
        action=z5ii_builder.StoreOnce,
        help="z5ii-full (default: V3.3C + Stage 2A/2B/2D BH-02d + UI), "
             "z5ii-bh02c (legacy Stage 2C rollback), "
             "z5ii-full-g20_30 (max distant eye), or z5ii-model-only (0 code/UI edits)",
    )
    p_z5.add_argument("--icons-dir", type=pathlib.Path, default=DEFAULT_ICONS_DIR, help="Optional custom 4-PNG icons directory")
    p_z5.add_argument("--out-dir", type=pathlib.Path, default=pathlib.Path("build/z5ii"), help="Build output directory")
    p_z5.add_argument("--out", type=pathlib.Path, default=None, help="Optional explicit output .zplugin path")
    z5ii_builder.add_stack_options(p_z5)
    p_z5.set_defaults(func=cmd_build_z5ii)

    p_z8 = sub.add_parser("build-z8-plugin", help="Build and replay an offline Z8 C 3.11 SAPLUGIN v6")
    z8_builder.add_arguments(p_z8)
    p_z8.set_defaults(func=cmd_build_z8_plugin)

    args = ap.parse_args(argv)
    if args.cmd == "build-z5ii" and args.profile is None:
        args.profile = "z5ii-full"
    if args.cmd in ("verify-dump", "probe-expeed7") and args.eg is not None and args.p0_second is not None:
        ap.error("--p0-second requires --p0 and cannot be used with --eg")
    if args.cmd == "build-z5ii":
        model_only = args.profile == "z5ii-model-only"
        try:
            z5ii_builder.check_options("model-only" if model_only else "full", not model_only,
                                       **z5ii_builder.stack_options(args))
        except ValueError as exc:
            ap.error(str(exc))
    if args.cmd in ("build-z5ii", "build-z8-plugin"):
        try:
            args.func(args)
        except (ValueError, RuntimeError, OSError) as exc:
            msg = str(exc)
            prefix = "" if msg.startswith("REFUSED:") else "REFUSED: "
            tag = "PatchConflictError: " if isinstance(exc, z5ii_builder.PatchConflictError) else ""
            sys.exit(f"{prefix}{tag}{msg}")
    else:
        args.func(args)


if __name__ == "__main__":
    main()
