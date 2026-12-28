"""Synthetic one-layer containers and transactional release outputs."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import zipfile
from unittest.mock import patch

import numpy as np

import furrykon_cli as cli
from pcnnp_tools import assemble_release as release, container, parser
from pcnnp_tools.outputs import OutputBatch, basename, check_outputs


class TempCase(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)


class OutputTests(TempCase):
    def test_portable_names(self):
        for name in ("", ".", "..", "../out", "a\\b", "NUL.txt", "COM1", "a:b", "a.", "a "):
            with self.subTest(name=name), self.assertRaises(ValueError):
                basename(name)
        self.assertEqual(basename("model.npz"), "model.npz")

    def test_aliases_and_duplicates(self):
        src = self.root / "source"
        src.touch()
        alias = self.root / "alias"
        alias.hardlink_to(src)
        for inputs, outputs in (([src], [src]), ([src], [alias]), ([], [src, alias]), ([], [src, src])):
            with self.assertRaisesRegex(ValueError, "Output conflict"):
                check_outputs(inputs, outputs)
        with OutputBatch([src]) as batch, self.assertRaisesRegex(ValueError, "Output conflict"):
            batch.stage(alias)

    def test_abort_and_failed_publish_restore_original(self):
        first = self.root / "first"
        first.write_bytes(b"original")
        for publish in (False, True):
            with self.subTest(publish=publish), self.assertRaises(OSError), OutputBatch([]) as batch:
                batch.stage(first).write_bytes(b"replacement")
                batch.stage(self.root / "new" / "second").write_bytes(b"new")
                last = batch.stage(self.root / "last")
                if not publish:
                    raise OSError("interrupted")
                last.unlink()
                batch.publish()
            self.assertEqual(list(self.root.iterdir()), [first])
            self.assertEqual(first.read_bytes(), b"original")

    def test_publish_replaces_on_same_volume(self):
        dest = self.root / "result"
        dest.write_bytes(b"old")
        with OutputBatch([]) as batch:
            staged = batch.stage(dest)
            self.assertEqual(staged.parent, dest.parent)
            staged.write_bytes(b"new")
            self.assertEqual(dest.read_bytes(), b"old")
            with patch("os.replace", wraps=os.replace) as replace:
                batch.publish()
                replace.assert_called_once_with(staged, dest)
        self.assertEqual(dest.read_bytes(), b"new")
        self.assertEqual(list(self.root.iterdir()), [dest])


class CoefficientTests(unittest.TestCase):
    def test_release_fp16(self):
        groups = [SimpleNamespace(name=f"group_{i:03d}") for i in range(113)]
        for npz_path, expected_sha, expected_ver in (
            (cli.WEIGHTS_NPZ, release.BUILTIN_WEIGHTS_SHA256, "v41_B_wiseft_a55"),
            (cli.WEIGHTS_V3_3C_NPZ, release.LEGACY_V3_3C_WEIGHTS_SHA256, "V3.3C"),
        ):
            with self.subTest(weights=npz_path.name):
                meta, arrays, digest = release._load_weights(npz_path, None, SimpleNamespace(groups=groups))
                self.assertEqual(digest, expected_sha)
                self.assertEqual(meta["version"], expected_ver)
                self.assertEqual(meta["stock_template_sha256"], release.STOCK_754_SHA256)
                self.assertEqual(len(arrays), 226)
                for key, arr in arrays.items():
                    self.assertEqual(arr.dtype, np.dtype("<f2"), key)
                    self.assertTrue(np.isfinite(arr).all(), key)
                release._check_fp16_clean(arrays)

    def test_nonfinite_and_subnormal(self):
        for bad in (np.nan, np.inf, -np.inf, 2 ** -24):
            with self.assertRaisesRegex(ValueError, "nonfinite or subnormal"):
                release._check_fp16_clean({"test": np.array([bad], dtype="<f2")})

    def test_monotone_knots_and_invalid_inputs(self):
        curve = np.linspace(0, 1, 1000)
        for source in (curve, np.zeros(1000)):
            result = release.warp_curve(source, 0.25, 0.75)
            self.assertTrue(np.all(np.diff(result) >= 0))
            self.assertEqual(result[[799, 949]].tolist(), [0.25, 0.75])
        for bad in (curve[:-1], curve[::-1], np.full(1000, np.nan), curve + 0.1):
            with self.assertRaisesRegex(ValueError, "monotone"):
                release.warp_curve(bad, 0.2, 0.5)
        for knots in ((0.5, 0.4), (-1, 0), (0, 2)):
            with self.assertRaisesRegex(ValueError, "r800"):
                release.warp_curve(curve, *knots)

    def test_rank_length_and_thresholds(self):
        with self.assertRaisesRegex(ValueError, "stock rank-table"):
            release.assemble_rank_table_bytes(b"", {})
        for gates in ([1, 1], [0, 1, 1], [1, 1.1, 1], [1, 1, np.nan]):
            with self.assertRaisesRegex(ValueError, "invalid gates"):
                release.assemble_rank_table_bytes(bytes(48068), {"gates": gates})


class AssemblyTests(TempCase):
    def setUp(self):
        super().setUp()
        # One synthetic geometry, one 16x16 block, bias and terminator.
        self.payload = struct.pack("<8H", 0x4080, 0x7000, 0x4480, 0x4C00, 1,
                                   0xA200, 0, 0) + bytes(2 * (256 + 16 + 1))
        self.parsed = parser.parse_payload(self.payload)
        header = bytearray(176)
        header[:8] = container.STOCK_MAGIC
        struct.pack_into("<I", header, 0x18, len(header))
        struct.pack_into("<3I", header, 0x40, 1, 2, 32)
        self.template = container.pack_container(self.payload, container.StockMetadata(bytes(header), None, ()))
        self.stock = self.root / "template"
        self.stock.write_bytes(self.template)
        self.args = cli._model_args(self.root / "out", stock=self.stock, allow_compatible_header=True)

    def test_header_opt_in_does_not_disable_validation(self):
        self.args.allow_compatible_header = False
        with self.assertRaisesRegex(ValueError, "--allow-compatible-header"):
            release.cmd_assemble(self.args)
        self.args.allow_compatible_header = True
        for malformed in (b"bad", self.template[:32], self.template[:-1], self.template[:-1] + b"x"):
            self.stock.write_bytes(malformed)
            with self.assertRaises(container.ContainerError):
                release.cmd_assemble(self.args)
        self.assertFalse(self.args.out_dir.exists())

    def synthetic_pack(self, fill=1):
        arrays = parser.unpack_weights(self.parsed)
        for array in arrays.values():
            array.fill(fill)
        expected = parser.repack_weights(self.parsed, arrays)
        pcnnp = container.pack_container(expected, container.parse_container(self.template).metadata)
        wrapped = container.pack_container(expected, container.Z8M1Metadata(slot=4, stock_header_size=176, tag=754))
        meta = dict(format="furrykon_cleanroom_pcnnp754_weights_v1", slot="754", active_groups=1,
                    version="fixture", stock_template_sha256=release.STOCK_754_SHA256,
                    expected_payload_sha256=sha256(expected).hexdigest(),
                    expected_pcnnp_sha256=sha256(pcnnp).hexdigest(),
                    expected_z8m1_sha256=sha256(wrapped).hexdigest(),
                    expected_pcnnp_filename="model.bin", expected_z8m1_filename="wrapped.BIN")
        self.args.weights = self.root / "synthetic.npz"
        return meta, arrays, expected

    def run_cli(self, *options, command="build-model"):
        argv = ["cli", command, "--stock-model", str(self.stock), "--allow-compatible-header",
                "--out-dir", str(self.args.out_dir), *options]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as log, patch.object(
                release, "STOCK_754_IMMUTABLE_SKELETON_SHA256", sha256(self.payload).hexdigest()):
            cli.main()
        return log.getvalue()

    def reject_pack(self, message, *options):
        with self.assertRaisesRegex(ValueError, message):
            self.run_cli("--weights", str(self.args.weights), *options)
        self.assertFalse(self.args.out_dir.exists())

    def test_external_pack_and_manifest(self):
        meta, arrays, expected = self.synthetic_pack()
        np.savez(self.args.weights, __meta_json__=json.dumps(meta), **arrays)
        digest = sha256(self.args.weights.read_bytes()).hexdigest()
        for command, options in (("build-model", ["--weights-sha256", digest.upper()]), ("build-z8", [])):
            with self.subTest(command=command):
                self.args.out_dir = self.root / f"out-{command}"
                self.run_cli("--weights", str(self.args.weights), *options, command=command)
                report = json.loads((self.args.out_dir / "assembled_manifest.json").read_text("utf8"))
                self.assertEqual(report["weights"], dict(path=self.args.weights.name, sha256=digest,
                                 version="fixture", format=meta["format"], active_groups=1,
                                 sha256_pinned=bool(options), is_builtin_release_weights=False))
                for name in ("model.bin", "wrapped.BIN"):
                    result = container.parse_container((self.args.out_dir / name).read_bytes())
                    self.assertEqual(result.payload, expected)

    def test_digest_checks_by_template(self):
        for mode in ("exact", "compatible", "short"):
            with self.subTest(mode=mode):
                stock_hash = sha256(self.template).hexdigest() if mode == "exact" else release.STOCK_754_SHA256
                with patch.object(release, "STOCK_754_SHA256", stock_hash):
                    meta, arrays, _ = self.synthetic_pack()
                    if mode == "short":
                        header = bytearray(self.template[:144])
                        struct.pack_into("<I", header, 0x18, 144)
                        struct.pack_into("<I", header, 0x44, 1)
                        self.stock.write_bytes(container.pack_container(
                            self.payload, container.StockMetadata(bytes(header), None, ())))
                    for kind in ("payload", "pcnnp", "z8m1"):
                        field = f"expected_{kind}_sha256"
                        meta[field] = meta[field].upper()
                        if (kind == "pcnnp" and mode != "exact") or (kind == "z8m1" and mode == "short"):
                            meta[field] = "0" * 64
                            continue
                        np.savez(self.args.weights, __meta_json__=json.dumps({**meta, field: "0" * 64}), **arrays)
                        self.reject_pack(f"(?i){kind} SHA-256 mismatch")
                    np.savez(self.args.weights, __meta_json__=json.dumps(meta), **arrays)
                    log = self.run_cli("--weights", str(self.args.weights))
                    report = json.loads((self.args.out_dir / "assembled_manifest.json").read_text("utf8"))
                    for kind, checked in (("pcnnp", mode == "exact"), ("z8m1", mode != "short")):
                        self.assertIs(report[kind + "_sha256_checked"], checked)
                        self.assertIn(kind.upper() + (" passed" if checked else " skipped"), log)
                    self.args.out_dir = self.root / ("after-" + mode)

    def test_required_fields_in_both_modes(self):
        for stock_hash in (sha256(self.template).hexdigest(), release.STOCK_754_SHA256):
            with patch.object(release, "STOCK_754_SHA256", stock_hash):
                meta, arrays, _ = self.synthetic_pack()
                for field in meta:
                    for missing in (True, False):
                        with self.subTest(stock_hash=stock_hash, field=field, missing=missing):
                            bad = dict(meta)
                            if missing:
                                del bad[field]
                            else:
                                bad[field] = None
                            np.savez(self.args.weights, __meta_json__=json.dumps(bad), **arrays)
                            self.reject_pack(field)

    def test_invalid_version_and_digest_syntax(self):
        meta, arrays, _ = self.synthetic_pack()
        for field in ("version", "expected_payload_sha256", "expected_pcnnp_sha256", "expected_z8m1_sha256"):
            for value in (("", "  ", float("nan")) if field == "version" else ("a" * 63, "x" * 64)):
                with self.subTest(field=field, value=value):
                    np.savez(self.args.weights, __meta_json__=json.dumps({**meta, field: value}), **arrays)
                    self.reject_pack(field)

    def test_archive_preflight_before_numpy(self):
        self.synthetic_pack()
        path = self.args.weights
        with patch.object(np, "load", side_effect=AssertionError("unexpected decode")):
            self.reject_pack("regular file")
            path.mkdir()
            self.reject_pack("regular file")
            path.rmdir()
            path.write_bytes(b"bad ZIP")
            self.reject_pack("invalid ZIP")
            with path.open("wb") as stream:
                stream.truncate(16 * 1024 * 1024 + 1)
            self.reject_pack("archive exceeds")
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name in ("a", "b"):
                    archive.writestr(name, bytes(8 * 1024 * 1024 + 1))
            self.reject_pack("uncompressed weights archive exceeds")
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("a", b"")
                with self.assertWarns(UserWarning):
                    archive.writestr("a", b"")
            self.reject_pack("duplicate ZIP")

    def test_existing_non_binary_outputs_preserved(self):
        meta, arrays, _ = self.synthetic_pack()
        out = self.args.out_dir
        out.mkdir()
        files = {"notes.txt": b"original", "assembled_manifest.json": b"previous", "backup.bin": b"stock-backup"}
        for name, data in files.items():
            (out / name).write_bytes(data)
        for field in ("expected_pcnnp_filename", "expected_z8m1_filename"):
            for name in ("notes.txt", "assembled_manifest.json"):
                with self.subTest(field=field, name=name):
                    np.savez(self.args.weights, __meta_json__=json.dumps({**meta, field: name}), **arrays)
                    with self.assertRaisesRegex(ValueError, "filename"):
                        self.run_cli("--weights", str(self.args.weights))
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, files)
            with self.subTest(field=field, name="backup.bin"):
                np.savez(self.args.weights, __meta_json__=json.dumps({**meta, field: "backup.bin"}), **arrays)
                with self.assertRaisesRegex(ValueError, "overwrite existing output"):
                    self.run_cli("--weights", str(self.args.weights))
                self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, files)

    def test_corrupt_compressed_member_raises_value_error(self):
        meta, arrays, _ = self.synthetic_pack()
        np.savez_compressed(self.args.weights, __meta_json__=json.dumps(meta), **arrays)
        raw = bytearray(self.args.weights.read_bytes())
        # Locate first local file header payload and corrupt its deflate stream byte
        name_len, extra_len = struct.unpack_from("<HH", raw, 26)
        raw[30 + name_len + extra_len] |= 6
        self.args.weights.write_bytes(raw)
        self.reject_pack("invalid ZIP weights archive")

    def test_default_pack_and_z5ii_scope(self):
        with patch.object(release, "cmd_assemble") as build:
            self.run_cli()
            args = build.call_args.args[0]
            self.assertEqual(args.weights, cli.WEIGHTS_NPZ)
            self.assertIsNone(args.weights_sha256)
        for option in ("--weights", "--weights-sha256"):
            argv = ["cli", "build-z5ii", "--eg", "fixture", option, "value"]
            with patch.object(sys, "argv", argv), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                cli.main()
            self.assertEqual(error.exception.code, 2)

    def test_full_coverage_even_with_self_consistent_payload_digest(self):
        meta, arrays, _ = self.synthetic_pack()
        for key in arrays:
            partial = arrays.copy()
            del partial[key]
            meta["expected_payload_sha256"] = sha256(parser.repack_weights(self.parsed, partial)).hexdigest()
            np.savez(self.args.weights, __meta_json__=json.dumps(meta), **partial)
            with self.subTest(key=key):
                self.reject_pack("missing=.*" + key)
        np.savez(self.args.weights, __meta_json__=json.dumps(meta), unknown=1, **arrays)
        self.reject_pack("extra=.*unknown")

    def test_pack_metadata(self):
        meta, arrays, _ = self.synthetic_pack()
        for field, value in (("format", "other"), ("slot", 754), ("active_groups", 2),
                             ("active_groups", True), ("stock_template_sha256", "wrong")):
            with self.subTest(field=field, value=value):
                np.savez(self.args.weights, __meta_json__=json.dumps({**meta, field: value}), **arrays)
                self.reject_pack(field)
        for fields in ({}, {"__meta_json__": "{"}, {"__meta_json__": "[]"}):
            np.savez(self.args.weights, **fields, **arrays)
            self.reject_pack("__meta_json__")

    def test_pack_digest_pin_before_decode(self):
        self.synthetic_pack()
        self.args.weights.write_bytes(b"invalid archive")
        for pin, message in (("a" * 63, "64 hexadecimal"), ("g" * 64, "64 hexadecimal"), ("0" * 64, "mismatch")):
            with self.subTest(pin=pin):
                self.reject_pack("--weights-sha256.*" + message, "--weights-sha256", pin)

    def test_valid_repack_cannot_replace_independently_pinned_pack(self):
        meta, arrays, _ = self.synthetic_pack()
        np.savez(self.args.weights, __meta_json__=json.dumps(meta), **arrays)
        pin = sha256(self.args.weights.read_bytes()).hexdigest()
        meta, arrays, _ = self.synthetic_pack(fill=2)
        np.savez(self.args.weights, __meta_json__=json.dumps(meta), **arrays)
        self.reject_pack("--weights-sha256 mismatch", "--weights-sha256", pin)

    def test_pack_output_names(self):
        meta, arrays, _ = self.synthetic_pack()
        for duplicate in ("model.bin", "MODEL.BIN"):
            np.savez(self.args.weights, __meta_json__=json.dumps({**meta, "expected_z8m1_filename": duplicate}), **arrays)
            self.reject_pack("distinct")
        for field in ("expected_pcnnp_filename", "expected_z8m1_filename"):
            for name in ("../evil.bin", "sub/a.bin", "NUL.bin"):
                with self.subTest(field=field, name=name):
                    np.savez(self.args.weights, __meta_json__=json.dumps({**meta, field: name}), **arrays)
                    self.reject_pack("filename")
                    self.assertFalse((self.root / "evil.bin").exists())

    def test_compatible_skeleton_and_immutable_mutation(self):
        meta, arrays, expected = self.synthetic_pack()
        np.savez(self.args.weights, __meta_json__=json.dumps(meta), **arrays)
        alternate = bytearray(self.template)
        alternate[8] = 42
        alternate[176 + self.parsed.mutable_spans[0].start + 1] = 60
        with patch.object(release, "STOCK_754_IMMUTABLE_SKELETON_SHA256", sha256(self.payload).hexdigest()):
            altered = alternate.copy()
            altered[176 + 8] ^= 1  # Geometry operand, still parseable.
            self.stock.write_bytes(altered)
            with self.assertRaisesRegex(ValueError, "Incompatible .* instruction skeleton"):
                release.cmd_assemble(self.args)
            self.assertFalse(self.args.out_dir.exists())
            self.stock.write_bytes(alternate)
            with redirect_stdout(StringIO()):
                release.cmd_assemble(self.args)
        for name in ("model.bin", "wrapped.BIN"):
            result = container.parse_container((self.args.out_dir / name).read_bytes())
            self.assertEqual(result.payload, expected)
            if name == "model.bin":
                self.assertEqual(result.header, alternate[:176])
        wrapped = bytearray((self.args.out_dir / "wrapped.BIN").read_bytes())
        for offset in (12, -1):
            corrupt = wrapped.copy()
            corrupt[offset] ^= 1
            with self.assertRaisesRegex(container.ContainerError, "CRC32"):
                container.parse_container(corrupt)

    def test_repack_rejects_wrong_dtype_and_immutable_changes(self):
        values = parser.unpack_weights(self.parsed)
        key = next(iter(values))
        with self.assertRaisesRegex(ValueError, "binary16"):
            parser.repack_weights(self.parsed, {key: values[key].astype("f4")})
        with self.assertRaisesRegex(ValueError, "immutable IPU stream"):
            release._check_immutable_unchanged(self.payload, b"x" + self.payload[1:], self.parsed)
