"""Offline seed-owner tests with fabricated containers, probabilities and NOR data."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zlib import crc32

import numpy as np

import furrykon_cli as cli
from pcnnp_tools import assemble_release as release, container, expeed7_probe as probe

BASE = 0x160000
END = 0x05980000
SERIAL = b"private-serial-sentinel"
DRAM = b"private-dram-sentinel"
CALIB = b"private-calibration-sentinel"
MIB = 1 << 20


def synthetic_model():
    # One group with zero coefficients, padded to 5681 commands with phase ops.
    payload = (struct.pack("<8H", 0x4080, 0x7000, 0x4480, 0x4C00, 1, 0xA200, 0, 0)
               + bytes(2 * (256 + 16)) + struct.pack("<H", 0x7000) * 5675 + bytes(2))
    header = bytearray(176)
    header[:8] = container.STOCK_MAGIC
    struct.pack_into("<I", header, 0x18, len(header))
    struct.pack_into("<3I", header, 0x40, 1, 2, 32)
    return container.pack_container(payload, container.StockMetadata(bytes(header), None, ()))


def synthetic_rank(gates=(0.30, 0.50, 0.80)):
    table = bytearray(48_068)
    table[24:48_024] = np.linspace(0, 1, 1000, dtype="<f4").tobytes() * 12
    struct.pack_into("<3f", table, 48_024, *gates)
    return bytes(table)


MODEL = synthetic_model()
RANK = synthetic_rank()
EG = bytes(64) + MODEL + RANK
EG += bytes(MIB - len(EG) - 1) + b"!"


def write_p0(path, length):
    with path.open("wb") as f:
        f.truncate(128 * MIB)
        for offset, marker in ((0xE0000, DRAM), (END, CALIB), (0x06300000, SERIAL), (BASE, EG)):
            f.seek(offset)
            f.write(marker)
        f.seek(BASE + length - 1)
        f.write(b"!")
        erased = b"\xff" * MIB
        while f.tell() < END:
            f.write(erased[:END - f.tell()])


class ProbeTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "private-directory"
        self.root.mkdir()
        self.first = self.root / "first.bin"
        self.second = self.root / "second.bin"
        self.eg = self.root / "input.bin"
        self.eg.write_bytes(EG)
        self.output = self.root / "stock.bin"
        self.report = self.root / "probe.json"

    def invoke(self, *args):
        argv = ["furrykon_cli.py", "probe-expeed7", *map(str, args)]
        stdout, stderr = StringIO(), StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(stdout), redirect_stderr(stderr):
            cli.main()
        return stdout.getvalue(), stderr.getvalue()

    def test_p0_dual_read_scrubbing_and_geometry(self):
        for model, version, unit, length, source in (
            ("z6iii", "C 2.01", 131072, 88_830_365, "known_profile"),
            ("z50ii", "C 1.11", 65536, MIB, "trimmed_ff_span"),
        ):
            with self.subTest(model=model):
                write_p0(self.first, length)
                shutil.copyfile(self.first, self.second)
                stdout, stderr = self.invoke("--model", model, "--p0", self.first, "--p0-second",
                                             self.second, "--out-eg", self.output, "--out-report", self.report)
                self.assertEqual(self.report.read_bytes(), stdout.encode())
                info = json.loads(stdout)
                self.assertEqual((info["target_fw"], info["unit_size"]), (version, unit))
                self.assertTrue(info["dual_read_identical"])
                self.assertTrue(info["privacy_scrubbed"])
                self.assertFalse(info["contains_vendor_bytes"])
                self.assertFalse(info["contains_serial_or_calibration"])
                self.assertEqual(info["input_basename"], self.first.name)
                self.assertNotIn(self.root.name, stdout)
                self.assertNotIn("bootloader_full_crc32", stdout)
                self.assertIsNone(info["bootloader_code_crc32"])
                self.assertIn("local_only_do_not_share_raw_dump", stderr)
                with self.first.open("rb") as source_file:
                    boot_crc = crc32(source_file.read(BASE))
                    self.assertIn(f"bootloader_full_crc32={boot_crc:08x}", stderr)
                    self.assertEqual(sha256(source_file.read(length)).hexdigest(), info["eg_sha256"])
                self.assertEqual(info["eg_len_source"], source)
                self.assertEqual(info["trimmed_non_ff_len"], length)
                self.assertEqual(info["eg_len"], length)
                data = self.output.read_bytes()
                self.assertEqual(len(data), length)
                self.assertEqual(sha256(data).hexdigest(), info["eg_sha256"])
                for marker in (SERIAL, DRAM, CALIB):
                    self.assertNotIn(marker, data)
                    self.assertNotIn(marker.decode(), stdout)
                self.assertEqual(info["pcnnp_containers"][0]["p0_offset_hex"], "0x00160040")
                rank = info["rank_tables"][0]
                self.assertEqual(int(rank["p0_offset_hex"], 16), BASE + 64 + len(MODEL))
                self.assertEqual(rank["sha256"], sha256(RANK).hexdigest())
                self.assertFalse(rank["exact_z5ii_754_rank_match"])
                np.testing.assert_allclose(rank["gates"], [0.3, 0.5, 0.8])
                del data

    def test_only_z5ii_publishes_a_verified_code_crc(self):
        for model, profile in probe.EXPEED7_NOR_PROFILES.items():
            self.assertEqual(profile.boot_code_len, 0xE0000 if model == "z5ii" else None)
        write_p0(self.first, 79_915_381)
        stdout, _ = self.invoke("--model", "z5ii", "--p0", self.first)
        self.assertEqual(json.loads(stdout)["bootloader_code_crc32"], f"{crc32(bytes(0xE0000)):08x}")

    def test_z9_ddr_change_has_no_public_effect(self):
        write_p0(self.first, 81_823_629)
        args = ("--model", "z9", "--p0", self.first)
        before, local_before = self.invoke(*args)
        with self.first.open("r+b") as f:
            f.seek(0x80000)
            f.write(DRAM)
        after, local_after = self.invoke(*args)
        self.assertNotEqual(local_before, local_after)
        self.assertEqual(before, after)
        info = json.loads(after)
        self.assertIsNone(info["bootloader_code_crc32"])
        self.assertIsNone(info["nor_unit_size_bytes"])
        self.assertIsNone(info["unit_size"])

    def test_minor_version_and_erased_end(self):
        size = 88_830_365
        write_p0(self.first, size + 1)
        report, data, _ = probe.probe("z6iii", p0=self.first)
        self.assertEqual((report["eg_len_source"], len(data)), ("trimmed_ff_span", size + 1))
        del data
        with self.first.open("r+b") as f:
            f.seek(BASE + size - 1)
            f.write(b"\xff\xff")
        report, data, _ = probe.probe("z6iii", p0=self.first)
        self.assertEqual((report["eg_len_source"], len(data)), ("known_profile", size))
        self.assertEqual(report["trimmed_non_ff_len"], size - 1)

    def test_full_window_excludes_first_calibration_byte(self):
        write_p0(self.first, END - BASE)
        info, data, _ = probe.probe("z50ii", p0=self.first)
        self.assertEqual(len(data), END - BASE)
        self.assertEqual(info["trimmed_non_ff_len"], len(data))
        self.assertEqual(data[-1:], b"!")
        self.assertNotIn(CALIB, data)

    def test_second_read_same_file_or_tail_mismatch(self):
        self.first.touch()
        self.second.hardlink_to(self.first)
        with self.assertRaisesRegex(SystemExit, "same file"):
            self.invoke("--model", "z6iii", "--p0", self.first, "--p0-second", self.second)
        self.second.unlink()
        for path in (self.first, self.second):
            with path.open("wb") as f:
                f.truncate(128 * MIB)
        with self.second.open("r+b") as f:
            f.seek(0x06300000)
            f.write(SERIAL)
        with self.assertRaisesRegex(SystemExit, "mismatch"):
            self.invoke("--model", "z50ii", "--p0", self.first, "--p0-second", self.second,
                        "--out-report", self.report)
        self.assertFalse(self.report.exists())

    def test_standalone_sizes_and_known_trailer(self):
        for size in (MIB - 1, END - BASE + 3):
            with self.eg.open("wb") as f:
                f.truncate(size)
            with self.assertRaisesRegex(ValueError, "Standalone EG"):
                probe.probe("z50ii", eg=self.eg)
        with self.eg.open("wb") as f:
            f.write(EG)
            f.seek(88_830_365)
            f.write(b"++")
        info, data, local = probe.probe("z6iii", eg=self.eg)
        self.assertIsNone(local)
        self.assertTrue(info["trailer_stripped"])
        self.assertEqual(len(data), 88_830_365)
        self.assertNotIn("p0_offset_hex", info["pcnnp_containers"][0])
        self.assertNotIn("p0_offset_hex", info["rank_tables"][0])

    def test_unverified_extra_bytes_never_extend_extraction(self):
        with self.eg.open("wb") as f:
            f.seek(END - BASE + 2 - len(MODEL))
            f.write(MODEL)
        info, _, _ = probe.probe("z50ii", eg=self.eg)
        self.assertFalse(info["trailer_stripped"])
        self.assertEqual(info["pcnnp_containers"], [])
        with self.assertRaisesRegex(SystemExit, "safe window"):
            self.invoke("--model", "z50ii", "--eg", self.eg, "--out-eg", self.output)
        self.assertFalse(self.output.exists())

    def test_reject_repository_and_output_aliases(self):
        for flag in ("--out-eg", "--out-stock-754", "--out-report"):
            with self.subTest(flag=flag), self.assertRaisesRegex(SystemExit, "outside"):
                self.invoke("--model", "z50ii", "--eg", self.eg, flag,
                            cli.REPO_ROOT / "docs" / ".." / self.root.parent.name)
        with self.assertRaisesRegex(SystemExit, "conflict"):
            self.invoke("--model", "z50ii", "--eg", self.eg, "--out-eg", self.eg)
        with self.assertRaisesRegex(SystemExit, "conflict"):
            self.invoke("--model", "z50ii", "--eg", self.eg, "--out-eg", self.output,
                        "--out-report", self.output)
        self.assertEqual(self.eg.read_bytes(), EG)

    def test_windows_extended_paths_and_case(self):
        for normal, extended in (
            (r"D:\project\repo", r"\\?\d:\PROJECT\Repo"),
            (r"\\server\share\repo", r"\\?\UNC\SERVER\share\Repo"),
        ):
            key = cli._windows_path_key(PureWindowsPath(normal))
            self.assertEqual(key, cli._windows_path_key(PureWindowsPath(extended)))
            self.assertFalse(cli._windows_path_key(PureWindowsPath(extended + "-other")).is_relative_to(key))
        if os.name == "nt":
            root = str(cli.REPO_ROOT).swapcase()
            extended = "\\\\?\\UNC\\" + root[2:] if root.startswith("\\\\") else "\\\\?\\" + root
            target = Path(extended) / self.root.parent.name / "report.json"
            for flag in ("--out-eg", "--out-stock-754", "--out-report"):
                with self.subTest(flag=flag), patch.object(cli, "probe") as scan:
                    with self.assertRaisesRegex(SystemExit, "outside"):
                        self.invoke("--model", "z6iii", "--eg", self.eg, flag, target)
                    scan.assert_not_called()

    def test_existing_ancestor_identity_blocks_repository_alias(self):
        # Simulate a drive alias whose spelling survives resolve(), including
        # missing intermediate directories below the existing alias.
        alias = self.root.resolve() / "alias"
        alias.mkdir()
        original = os.path.samefile

        def samefile(left, right):
            return original(cli.REPO_ROOT if left == alias else left, right)

        with patch("os.path.samefile", side_effect=samefile):
            with self.assertRaisesRegex(SystemExit, "outside"):
                self.invoke("--model", "z50ii", "--eg", self.eg, "--out-report",
                            alias / "docs" / "new" / "probe.json")
        self.assertEqual(list(alias.iterdir()), [])

    def test_duplicate_model_is_a_usage_error(self):
        for second in ("z5ii", "z50ii"):
            argv = ["furrykon_cli.py", "probe-expeed7", "--model", "z5ii", f"--model={second}",
                    "--eg", str(self.eg)]
            err = StringIO()
            with patch.object(sys, "argv", argv), redirect_stderr(err), self.assertRaises(SystemExit) as result:
                cli.main()
            self.assertEqual(result.exception.code, 2)
            self.assertIn("--model may only be specified once", err.getvalue())

    def test_unique_skeleton_and_ambiguous_extraction(self):
        args = ("--model", "z50ii", "--eg", self.eg, "--out-stock-754", self.output,
                "--out-report", self.report)
        with self.assertRaisesRegex(SystemExit, "found 0"):
            self.invoke(*args)
        self.assertFalse(self.report.exists())
        payload = container.parse_container(MODEL).payload
        with patch.object(release, "STOCK_754_IMMUTABLE_SKELETON_SHA256", sha256(payload).hexdigest()):
            changed = bytearray(EG)
            changed[64 + 176 + 16] = 1  # Mutable weight lane.
            self.eg.write_bytes(changed)
            stdout, _ = self.invoke(*args)
            match = json.loads(stdout)["pcnnp_containers"][0]
            self.assertFalse(match["exact_stock_754_match"])
            self.assertTrue(match["skeleton_match"])
            self.assertTrue(match["compatible_with_v33c_weights"])
            self.assertEqual(match["command_count"], 5681)
            self.assertEqual(self.output.read_bytes(), changed[64:64 + len(MODEL)])
            self.eg.write_bytes(EG + MODEL)
            with self.assertRaisesRegex(SystemExit, "found 2"):
                self.invoke(*args)
            self.assertEqual(self.report.read_text(), stdout)

    def test_bad_headers_padding_and_unknown_payload(self):
        damaged = bytearray(MODEL)
        struct.pack_into("<I", damaged, 0x28, 0xFFFFFFF0)
        bad_padding = MODEL[:-1] + b"x"
        unsupported = MODEL[:176] + b"xx" + MODEL[178:]
        with patch.object(release, "STOCK_754_SHA256", sha256(MODEL).hexdigest()):
            results = probe.scan_containers(bytes(damaged) + bad_padding + unsupported + MODEL + MODEL[:50])
        self.assertEqual(len(results), 2)
        self.assertIsNone(results[0]["immutable_skeleton_sha256"])
        self.assertFalse(results[0]["compatible_with_v33c_weights"])
        self.assertTrue(results[1]["exact_stock_754_match"])
        self.assertTrue(results[1]["compatible_with_v33c_weights"])

    def test_rank_candidates_require_aligned_finite_monotone_curves_and_valid_gates(self):
        for value in (np.nan, np.inf, -0.1, 1.1, 0.1):
            table = bytearray(RANK)
            struct.pack_into("<f", table, 24 + 4 * 11_500, value)
            self.assertEqual(probe.scan_rank_tables(bytes(table)), [])
        for table in (b"x" + RANK, RANK[:-1], synthetic_rank((1.1, 0.5, 0.8)),
                      synthetic_rank((0.3, np.nan, 0.8))):
            self.assertEqual(probe.scan_rank_tables(table), [])
        with patch.object(release, "STOCK_RANK_754_Z5II_C120_SHA256", sha256(RANK).hexdigest()):
            tables = probe.scan_rank_tables(RANK + synthetic_rank((0.5, 0.5, 0.8)))
        self.assertEqual(len(tables), 2)
        self.assertTrue(tables[0]["exact_z5ii_754_rank_match"])
        self.assertFalse(tables[1]["exact_z5ii_754_rank_match"])

    def test_cli_exit_codes(self):
        for status, arguments in (
            (2, []), (2, ["--model", "other", "--eg", self.eg]),
            (2, ["--model", "zf", "--eg", self.eg, "--p0", self.eg]),
            (2, ["--model", "zr", "--eg", self.eg, "--p0-second", self.eg]),
            (1, ["--model", "z5ii", "--p0", self.eg]),
            (0, ["--model", "z50ii", "--eg", self.eg]),
        ):
            with self.subTest(arguments=arguments):
                command = [sys.executable, "-B", *(["-O"] if sys.flags.optimize else []),
                           cli.__file__, "probe-expeed7", *arguments]
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, status, result.stderr)
                if status:
                    self.assertEqual(result.stdout, "")
                    self.assertNotIn("Traceback", result.stderr)
                else:
                    report = json.loads(result.stdout)
                    self.assertIsNone(report["dual_read_identical"])
                    self.assertEqual(report["eg_len"], MIB)
                    self.assertFalse(report["trailer_stripped"])
