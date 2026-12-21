"""Clean-room exporter & deterministic assembler for FurryKON PCNNP 754 releases.

Zero PyTorch dependency (Python 3.10+ stdlib + NumPy only).
- `extract`: Extracts ONLY trained FP16 active coefficient groups into a clean `.npz`
  (0 bytes of vendor headers or IPU microcode) and pure numeric curve knots into `.json`.
- `assemble`: Takes user-supplied stock `pcnnp_754_airplane.bin` (and optionally stock
  48,068 B Z5II C 1.20 rank-table), verifies stock SHA-256s, re-injects only the trained
  FP16 weights and curve warps, validates 0 immutable-byte diffs & 0 NaN/Inf/subnormal
  FP16 values, and verifies exact byte-for-byte SHA-256 match against expected digests.
"""

from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import zlib

import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "src.pcnnp_tools"

from .outputs import OutputBatch, basename
from .container import Z8M1Metadata, pack_container, parse_container
from .parser import parse_payload, repack_weights, unpack_weights

STOCK_754_SHA256 = "3962a9c1c2f2e0fb298cde36fa4254805d7d19495af88e732c33417c83db3c44"
# Immutable instruction-graph skeleton digest (mutable weight spans zeroed out; 5,681 cmds / 1,540,550 B)
STOCK_754_IMMUTABLE_SKELETON_SHA256 = "fb4d6dce51cfb96b31ed2649854af1908157a8f76a8ff5466bbca7c88541e8c2"
STOCK_RANK_754_Z5II_C120_SHA256 = "3f5bb2f98df106cbaa2e0a3b7e4e4a282f675774138f88bf5496c12de2919a32"
Z5II_C120_P0_SIZE = 134_217_728
Z5II_C120_EG_BASE = 0x160000
Z5II_C120_EG_LEN = 79_915_381
Z5II_C120_MODEL_754_P0_OFF = 0x025F0000
Z5II_C120_MODEL_754_EG_OFF = Z5II_C120_MODEL_754_P0_OFF - Z5II_C120_EG_BASE
Z5II_C120_MODEL_754_BYTES = 1_540_736
Z5II_C120_RANK_754_P0_OFF = 0x01F7E3AC
Z5II_C120_RANK_754_EG_OFF = Z5II_C120_RANK_754_P0_OFF - Z5II_C120_EG_BASE
RANK_SIZE = 48_068
RANK_GATES_OFF = 48_024
Z8M1_SLOT_754 = 4
Z8M1_TAG_754 = 754


def _read_slice(path: Path, offset: int, size: int) -> bytes:
    with path.open("rb") as fh:
        fh.seek(offset)
        data = fh.read(size)
    if len(data) != size:
        raise ValueError(f"{path}: expected {size} bytes at 0x{offset:X}, got {len(data)}")
    return data


def _sha256_bytes(data: bytes) -> str:
    return sha256(data).hexdigest()


def _check_fp16_clean(weights: dict[str, np.ndarray]) -> None:
    """Reject NaN, Inf, or FP16 subnormal values (EXPEED 7 RTZ/FTZ contract)."""
    for key, arr in weights.items():
        bits = np.asarray(arr, dtype="<f2").view("<u2")
        exp = (bits >> 10) & 0x1F
        mant = bits & 0x3FF
        is_nonfinite = exp == 0x1F
        is_subnormal = (exp == 0) & (mant != 0)
        n_bad = int(np.count_nonzero(is_nonfinite | is_subnormal))
        if n_bad:
            raise ValueError(f"{key}: found {n_bad} nonfinite or subnormal FP16 entries")


def _check_immutable_unchanged(stock_payload: bytes, new_payload: bytes, parsed) -> None:
    """Verify 0 bytes changed outside the 113 active mutable FP16 coefficient spans."""
    if len(stock_payload) != len(new_payload):
        raise ValueError(f"payload length mismatch: {len(stock_payload)} vs {len(new_payload)}")
    mask = np.zeros(len(stock_payload), dtype=bool)
    for span in parsed.mutable_spans:
        mask[span.start:span.end] = True
    a = np.frombuffer(stock_payload, dtype=np.uint8)
    b = np.frombuffer(new_payload, dtype=np.uint8)
    diff_immutable = int(np.count_nonzero((a != b) & (~mask)))
    if diff_immutable != 0:
        raise ValueError(f"immutable IPU stream modified: {diff_immutable} bytes differ")


def warp_curve(stock_curve: np.ndarray, target_r800: float, target_r950: float) -> np.ndarray:
    """Exact monotone curve warp used by FurryKON rank-table calibrator."""
    c = np.asarray(stock_curve, dtype=np.float64)
    if c.shape != (1000,) or not (0 <= c[0] <= c[-1] <= 1 and np.all(np.diff(c) >= 0)):
        raise ValueError("expected one monotone 1000-bin probability curve")
    if not 0 <= target_r800 <= target_r950 <= 1:
        raise ValueError("expected 0 <= r800 <= r950 <= 1")
    knots = [
        (0, min(c[0], target_r800)),
        (799, target_r800),
        (949, target_r950),
        (999, max(c[-1], target_r950)),
    ]
    result = np.empty(1000, dtype="<f4")
    for (i, a), (j, b) in zip(knots, knots[1:]):
        span = c[j] - c[i]
        t = (c[i:j + 1] - c[i]) / span if span else np.linspace(0, 1, j - i + 1)
        result[i:j + 1] = a + (b - a) * t
        result[i], result[j] = a, b
    return np.maximum.accumulate(result)


def assemble_rank_table_bytes(stock_rank_bytes: bytes, spec: dict) -> bytes:
    """Rebuild one 48,068 B rank-table from stock + clean-room JSON spec."""
    if len(stock_rank_bytes) != RANK_SIZE:
        raise ValueError(f"expected {RANK_SIZE} B stock rank-table, got {len(stock_rank_bytes)}")
    stock_tables = np.frombuffer(stock_rank_bytes, "<f4", 12000, 24).reshape(12, 1000).copy()
    new_tables = stock_tables.copy()
    for idx_str, knot in spec.get("warped_curves", {}).items():
        idx = int(idx_str)
        if "curve_f32_zlib_b64" in knot:
            raw_f32 = zlib.decompress(base64.b64decode(knot["curve_f32_zlib_b64"]))
            new_tables[idx] = np.frombuffer(raw_f32, dtype="<f4", count=1000)
        else:
            new_tables[idx] = warp_curve(stock_tables[idx], float(knot["r800"]), float(knot["r950"]))
    new_tables = np.maximum.accumulate(new_tables.clip(0, 1).astype("<f4"), axis=1)
    gates = tuple(float(g) for g in spec["gates"])
    if len(gates) != 3 or not all(0 < g <= 1 for g in gates):
        raise ValueError(f"invalid gates: {gates}")
    raw = bytearray(stock_rank_bytes)
    raw[24:RANK_GATES_OFF] = new_tables.astype("<f4", copy=False).tobytes()
    struct.pack_into("<3f", raw, RANK_GATES_OFF, *gates)
    out = bytes(raw)
    exp = spec.get("expected_sha256")
    if exp and _sha256_bytes(out) != exp:
        raise ValueError(f"rank-table {spec['filename']} SHA-256 mismatch: got {_sha256_bytes(out)}, expected {exp}")
    return out


def cmd_extract(args: argparse.Namespace) -> None:
    basename(args.pcnnp_name)
    basename(args.z8m1_name)
    if args.out_weights.suffix != ".npz":
        raise ValueError("--out-weights requires a .npz filename")
    ranks = [Path(x.split("=", 1)[1]) for x in (args.rank_tables or [])]
    if any((args.stock_rank_table, ranks, args.out_curves)) and not all((args.stock_rank_table, ranks, args.out_curves)):
        raise ValueError("Provide --stock-rank-table, --rank-tables and --out-curves together")
    with OutputBatch([args.stock_model, args.trained_model, args.stock_rank_table, *ranks]) as batch:
        _extract(args, batch)
        batch.publish()


def _extract(args, batch):
    stock_bytes = args.stock_model.read_bytes()
    if _sha256_bytes(stock_bytes) != STOCK_754_SHA256:
        raise ValueError(f"stock model SHA-256 mismatch: {_sha256_bytes(stock_bytes)}")
    trained_bytes = args.trained_model.read_bytes()
    c_stock = parse_container(stock_bytes)
    c_trained = parse_container(trained_bytes)
    parsed_stock = parse_payload(c_stock.payload)
    parsed_trained = parse_payload(c_trained.payload)
    _check_immutable_unchanged(c_stock.payload, c_trained.payload, parsed_stock)

    weights = unpack_weights(parsed_trained)
    _check_fp16_clean(weights)

    # Verify exact roundtrip before writing clean-room .npz
    rebuilt_payload = repack_weights(parsed_stock, weights)
    if rebuilt_payload != c_trained.payload:
        raise ValueError("extract self-check failed: repacked payload != trained payload")
    rebuilt_pcnnp = pack_container(rebuilt_payload, c_stock.metadata)
    rebuilt_z8m1 = pack_container(
        rebuilt_payload,
        Z8M1Metadata(slot=Z8M1_SLOT_754, stock_header_size=c_stock.metadata.header_size, tag=Z8M1_TAG_754),
    )

    meta = {
        "format": "furrykon_cleanroom_pcnnp754_weights_v1",
        "version": args.version,
        "slot": "754",
        "active_groups": len(parsed_stock.groups),
        "stock_template_sha256": STOCK_754_SHA256,
        "expected_payload_sha256": _sha256_bytes(rebuilt_payload),
        "expected_pcnnp_sha256": _sha256_bytes(rebuilt_pcnnp),
        "expected_z8m1_sha256": _sha256_bytes(rebuilt_z8m1),
        "expected_pcnnp_filename": args.pcnnp_name,
        "expected_z8m1_filename": args.z8m1_name,
    }
    weights_file = batch.stage(args.out_weights)
    np.savez_compressed(
        weights_file,
        __meta_json__=np.array(json.dumps(meta, sort_keys=True)),
        **weights,
    )
    print(f"[EXTRACT OK] {args.out_weights} ({weights_file.stat().st_size:,} B, {len(weights)//2} groups)")
    print(f"  expected PCNNP sha256: {meta['expected_pcnnp_sha256']}")
    print(f"  expected Z8M1  sha256: {meta['expected_z8m1_sha256']}")

    if args.stock_rank_table and args.rank_tables and args.out_curves:
        stock_rank_bytes = args.stock_rank_table.read_bytes()
        if _sha256_bytes(stock_rank_bytes) != STOCK_RANK_754_Z5II_C120_SHA256:
            raise ValueError("stock rank-table SHA-256 mismatch")
        stock_tables = np.frombuffer(stock_rank_bytes, "<f4", 12000, 24).reshape(12, 1000)
        profiles = []
        for entry in args.rank_tables:
            role, path_str = entry.split("=", 1)
            rp = Path(path_str)
            rb = rp.read_bytes()
            if len(rb) != RANK_SIZE:
                raise ValueError(f"{rp}: expected {RANK_SIZE} B")
            rt = np.frombuffer(rb, "<f4", 12000, 24).reshape(12, 1000)
            gates = [round(float(g), 6) for g in struct.unpack_from("<3f", rb, RANK_GATES_OFF)]
            warped = {}
            for i in range(12):
                if not np.array_equal(rt[i], stock_tables[i]):
                    c_bytes = rt[i].astype("<f4", copy=False).tobytes()
                    warped[str(i)] = {
                        "r800": round(float(rt[i, 799]), 4),
                        "r950": round(float(rt[i, 949]), 4),
                        "curve_f32_zlib_b64": base64.b64encode(zlib.compress(c_bytes, level=9)).decode("ascii"),
                    }
            spec = {
                "role": role,
                "filename": rp.name,
                "gates": gates,
                "warped_curves": warped,
                "expected_sha256": _sha256_bytes(rb),
            }
            # Self-verify exact byte-for-byte reproduction from clean knots!
            rebuilt_rb = assemble_rank_table_bytes(stock_rank_bytes, spec)
            if rebuilt_rb != rb:
                raise ValueError(f"rank-table knot roundtrip mismatch on {rp.name}")
            profiles.append(spec)
            print(f"  [CURVE OK] {role}: {rp.name} (gates={gates}, changed={len(warped)}, sha256={spec['expected_sha256'][:16]}...)")

        curves_doc = {
            "format": "furrykon_cleanroom_rank_curves_v1",
            "version": args.version,
            "stock_rank_table_sha256": STOCK_RANK_754_Z5II_C120_SHA256,
            "profiles": profiles,
        }
        curves_file = batch.stage(args.out_curves)
        curves_file.write_text(json.dumps(curves_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"[CURVES OK] {args.out_curves} ({curves_file.stat().st_size:,} B, {len(profiles)} profiles)")


def cmd_assemble(args: argparse.Namespace) -> None:
    with OutputBatch(assembly_inputs(args)) as batch:
        assemble(args, batch)
        batch.publish()


def assembly_inputs(args):
    return [args.stock_model, args.z5ii_p0_dump, args.z5ii_eg, args.stock_rank_table, args.weights, args.curves]


def assemble(args, batch: OutputBatch):
    if sum(source is not None for source in (args.stock_model, args.z5ii_p0_dump, args.z5ii_eg)) != 1:
        raise ValueError("Provide exactly one stock model, P0 or EG input")
    if args.stock_model and bool(args.curves) != bool(args.stock_rank_table):
        raise ValueError("--stock-model requires --curves and --stock-rank-table together for rank assembly")
    if not args.stock_model and args.stock_rank_table:
        raise ValueError("--stock-rank-table is only valid with --stock-model")
    out_dir: Path = args.out_dir
    report: dict = {"assembled": {}}

    if args.z5ii_p0_dump:
        p0_size = args.z5ii_p0_dump.stat().st_size
        if p0_size != Z5II_C120_P0_SIZE:
            raise ValueError(f"Expected 128 MiB Z5II P0_read1.bin ({Z5II_C120_P0_SIZE} B), got {p0_size} B")
        stock_bytes = _read_slice(args.z5ii_p0_dump, Z5II_C120_MODEL_754_P0_OFF, Z5II_C120_MODEL_754_BYTES)
        stock_rank_bytes = (
            _read_slice(args.z5ii_p0_dump, Z5II_C120_RANK_754_P0_OFF, RANK_SIZE)
            if args.curves else None
        )
    elif args.z5ii_eg:
        eg_size = args.z5ii_eg.stat().st_size
        if eg_size not in (Z5II_C120_EG_LEN, Z5II_C120_EG_LEN + 2):
            raise ValueError(
                f"Expected Z5II C 1.20 stock EG ({Z5II_C120_EG_LEN:,} B or +2 B CRC trailer), got {eg_size:,} B"
            )
        stock_bytes = _read_slice(args.z5ii_eg, Z5II_C120_MODEL_754_EG_OFF, Z5II_C120_MODEL_754_BYTES)
        stock_rank_bytes = (
            _read_slice(args.z5ii_eg, Z5II_C120_RANK_754_EG_OFF, RANK_SIZE)
            if args.curves else None
        )
    elif args.stock_model:
        stock_bytes = args.stock_model.read_bytes()
        stock_rank_bytes = args.stock_rank_table.read_bytes() if (args.curves and args.stock_rank_table) else None
    else:
        raise ValueError("Provide --z5ii-p0-dump <P0_read1.bin>, --z5ii-eg <stock_eg.bin>, or --stock-model <pcnnp_754_airplane.bin>")

    stock_sha = _sha256_bytes(stock_bytes)
    exact_template_match = (stock_sha == STOCK_754_SHA256)
    allow_compat = bool(getattr(args, "allow_compatible_header", False))
    if not exact_template_match and not allow_compat:
        raise ValueError(
            f"Stock pcnnp_754_airplane.bin SHA-256 mismatch!\n"
            f"  got     : {stock_sha}\n"
            f"  expected: {STOCK_754_SHA256}\n"
            f"  hint    : If assembling for another EXPEED 7 body whose PCNNP 754 container header differs\n"
            f"            but shares the identical 5,681-command instruction skeleton, retry with --allow-compatible-header."
        )
    c_stock = parse_container(stock_bytes)
    parsed_stock = parse_payload(c_stock.payload)

    if not exact_template_match:
        masked = bytearray(c_stock.payload)
        for span in parsed_stock.mutable_spans:
            masked[span.start : span.end] = bytes(span.end - span.start)
        skel_sha = _sha256_bytes(bytes(masked))
        if skel_sha != STOCK_754_IMMUTABLE_SKELETON_SHA256:
            raise ValueError(
                "REFUSED: Incompatible PCNNP 754 instruction skeleton! "
                f"got={skel_sha}, expected={STOCK_754_IMMUTABLE_SKELETON_SHA256}. "
                "V3.3C weights can only be repacked onto an identical 5,681-command PCNNP 754 graph."
            )
        print(f"[COMPAT] Matched identical 5,681-command PCNNP 754 skeleton ({skel_sha[:16]}...) with alternate container header.")

    with np.load(args.weights, allow_pickle=False) as data:
        meta = json.loads(str(data["__meta_json__"].item()))
        if meta.get("stock_template_sha256") != STOCK_754_SHA256:
            raise ValueError("weights archive targets an unexpected stock template SHA-256")
        weights = {k: data[k] for k in data.files if k != "__meta_json__"}

    _check_fp16_clean(weights)
    new_payload = repack_weights(parsed_stock, weights)
    _check_immutable_unchanged(c_stock.payload, new_payload, parsed_stock)

    pay_sha = _sha256_bytes(new_payload)
    if pay_sha != meta["expected_payload_sha256"]:
        raise ValueError(f"assembled payload SHA-256 mismatch: {pay_sha} != {meta['expected_payload_sha256']}")

    pcnnp_bytes = pack_container(new_payload, c_stock.metadata)
    z8m1_bytes = pack_container(
        new_payload,
        Z8M1Metadata(slot=Z8M1_SLOT_754, stock_header_size=c_stock.metadata.header_size, tag=Z8M1_TAG_754),
    )
    pcnnp_sha = _sha256_bytes(pcnnp_bytes)
    z8m1_sha = _sha256_bytes(z8m1_bytes)
    if exact_template_match:
        if pcnnp_sha != meta["expected_pcnnp_sha256"]:
            raise ValueError("assembled PCNNP SHA-256 mismatch")
        if z8m1_sha != meta["expected_z8m1_sha256"]:
            raise ValueError("assembled Z8M1 SHA-256 mismatch")

    p_pcnnp = out_dir / basename(meta["expected_pcnnp_filename"])
    p_z8m1 = out_dir / basename(meta["expected_z8m1_filename"])
    batch.stage(p_pcnnp).write_bytes(pcnnp_bytes)
    batch.stage(p_z8m1).write_bytes(z8m1_bytes)
    report["assembled"]["model_pcnnp"] = {
        "path": str(p_pcnnp),
        "bytes": len(pcnnp_bytes),
        "sha256": pcnnp_sha,
        "exact_z5ii_z8_template_match": exact_template_match,
        "z5ii_p0_offset": "0x025F0000",
        "z5ii_nor_units": "607..630",
    }
    report["assembled"]["model_z8m1"] = {
        "path": str(p_z8m1),
        "bytes": len(z8m1_bytes),
        "sha256": z8m1_sha,
        "z8_fenestra_slot": 4,
    }
    print(f"[ASSEMBLE OK] {p_pcnnp.name} ({len(pcnnp_bytes):,} B) sha256={pcnnp_sha}")
    print(f"[ASSEMBLE OK] {p_z8m1.name} ({len(z8m1_bytes):,} B) sha256={z8m1_sha}")

    if args.curves and stock_rank_bytes is not None:
        sr_sha = _sha256_bytes(stock_rank_bytes)
        if sr_sha != STOCK_RANK_754_Z5II_C120_SHA256:
            raise ValueError(
                f"Stock Z5II C 1.20 rank-table SHA-256 mismatch!\n"
                f"  got     : {sr_sha}\n"
                f"  expected: {STOCK_RANK_754_Z5II_C120_SHA256}"
            )
        curves_doc = json.loads(args.curves.read_text(encoding="utf-8"))
        report["assembled"]["rank_tables"] = []
        for spec in curves_doc["profiles"]:
            rb = assemble_rank_table_bytes(stock_rank_bytes, spec)
            rp = out_dir / basename(spec["filename"])
            batch.stage(rp).write_bytes(rb)
            entry = {
                "role": spec["role"],
                "path": str(rp),
                "bytes": len(rb),
                "gates": spec["gates"],
                "sha256": spec["expected_sha256"],
            }
            report["assembled"]["rank_tables"].append(entry)
            print(f"[ASSEMBLE OK] {rp.name} ({len(rb):,} B, gates={spec['gates']}) sha256={spec['expected_sha256']}")

    manifest_out = out_dir / "assembled_manifest.json"
    batch.stage(manifest_out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[DONE] All SHA-256 integrity gates PASSED -> {manifest_out}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ex = sub.add_parser("extract", help="Export clean-room FP16 weights (.npz) and curve knots (.json)")
    p_ex.add_argument("--stock-model", type=Path, required=True)
    p_ex.add_argument("--trained-model", type=Path, required=True)
    p_ex.add_argument("--out-weights", type=Path, required=True)
    p_ex.add_argument("--version", default="V3.3C")
    p_ex.add_argument("--pcnnp-name", default="pcnnp_754_fursuit_v3_3c.bin")
    p_ex.add_argument("--z8m1-name", default="PCNNP754_FURSUIT_V3_3C.BIN")
    p_ex.add_argument("--stock-rank-table", type=Path)
    p_ex.add_argument("--rank-tables", nargs="*", help="role=path pairs, e.g. primary=rank.bin")
    p_ex.add_argument("--out-curves", type=Path)

    p_as = sub.add_parser("assemble", help="Deterministically assemble binaries from clean-room weights + user stock files")
    sources = p_as.add_mutually_exclusive_group(required=True)
    sources.add_argument("--z5ii-p0-dump", type=Path, help="Plaintext 128 MiB Z5II C 1.20 NOR dump (P0_read1.bin, 0 keys needed)")
    sources.add_argument("--z5ii-eg", type=Path, help="Standalone plaintext Z5II C 1.20 stock EG binary (79,915,381 B or +2 B CRC)")
    sources.add_argument("--stock-model", type=Path, help="Standalone stock pcnnp_754_airplane.bin (if not using --z5ii-p0-dump/--z5ii-eg)")
    p_as.add_argument("--weights", type=Path, required=True)
    p_as.add_argument("--stock-rank-table", type=Path, help="Standalone 48,068 B Z5II C 1.20 stock rank-table (only with --stock-model and --curves)")
    p_as.add_argument("--curves", type=Path)
    p_as.add_argument("--allow-compatible-header", action="store_true", help="Allow other EXPEED 7 models whose container header differs if the 5,681-command immutable skeleton matches 100%")
    p_as.add_argument("--out-dir", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.cmd == "extract":
        cmd_extract(args)
    else:
        cmd_assemble(args)


if __name__ == "__main__":
    main()
