"""Exercise real boot framing and CLI policy with synthetic reference digests."""
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zlib import crc32

import furrykon_cli as cli

builder = cli.z5ii_builder
UNIT = 65536
PARAM = 14 * UNIT
END = 22 * UNIT


class BootTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = bytearray(128 << 20)
        cls.addClassCleanup(delattr, cls, "data")
        cls.data[PARAM:END] = b"\xff" * (END - PARAM)
        struct.pack_into("<4s4xI16x4s", cls.data, PARAM, b"SAVE", 32, b"ENDM")
        code = cls.data[:PARAM]
        known = patch.multiple(builder, BOOT_CODE_KNOWN_SHA256S={sha256(code).hexdigest()},
                               BOOT_CODE_KNOWN_CRC32S={crc32(code)})
        known.start()
        cls.addClassCleanup(known.stop)

    def modified(self, at):
        self.data[at] ^= 1
        try:
            return builder.inspect_p0_bootloader(self.data)
        finally:
            self.data[at] ^= 1

    def test_per_camera_training_data(self):
        original = builder.inspect_p0_bootloader(self.data)
        changed = self.modified(PARAM + 12)
        for info in (original, changed):
            for key in ("boot_params_layout_ok", "boot_u15_erased", "boot_reserved_erased",
                        "bootloader_layout_verified", "bootloader_code_known"):
                self.assertTrue(info[key], key)
            self.assertEqual(info["boot_u14_payload_bytes"], 32)
            self.assertEqual(info["boot_warnings"], [])
        for field in ("bootloader_full_crc32", "boot_u14_crc32"):
            self.assertNotEqual(original[field], changed[field])
        self.assertEqual(original["bootloader_code_crc32"], changed["bootloader_code_crc32"])
        self.assertEqual(original, self.modified(END))

    def test_bad_frames_and_reserved_regions(self):
        for offset in (0, 9, 28, 32, UNIT - 1):
            with self.subTest(offset=offset):
                unit = self.data[PARAM:PARAM + UNIT]
                unit[offset] ^= 1
                length = struct.unpack_from("<I", unit, 8)[0]
                info = self.modified(PARAM + offset)
                self.assertFalse(info["bootloader_layout_verified"])
                self.assertFalse(info["boot_params_layout_ok"])
                self.assertEqual(info["boot_warnings"], [
                    f"Unexpected Unit 14 boot-parameters framing (CRC-32={crc32(unit):08x}, "
                    f"head={unit[:4]!r}, len={length}): pause and review before flashing."
                ])
        for at, field, warning in (
            (15 * UNIT, "boot_u15_erased", "Unit 15 (secondary boot-parameter slot) is non-empty"),
            (16 * UNIT, "boot_reserved_erased", "Reserved BootLoader Units 16..21 are not all 0xFF"),
            (END - 1, "boot_reserved_erased", "Reserved BootLoader Units 16..21 are not all 0xFF"),
        ):
            info = self.modified(at)
            self.assertFalse(info[field])
            self.assertFalse(info["bootloader_layout_verified"])
            self.assertEqual(info["boot_warnings"], [warning + "; pause and review before flashing."])

    def test_code_digest_and_crc_are_both_required(self):
        code = self.data[:PARAM]
        code[-1] ^= 1
        for override in ({"BOOT_CODE_KNOWN_SHA256S": {sha256(code).hexdigest()}},
                         {"BOOT_CODE_KNOWN_CRC32S": {crc32(code)}}):
            with patch.multiple(builder, **override):
                info = self.modified(PARAM - 1)
            self.assertFalse(info["bootloader_layout_verified"])
            self.assertEqual(info["boot_warnings"], [
                f"Unknown BootLoader code Units 0..13 (CRC-32={crc32(code):08x}, "
                f"SHA-256={sha256(code).hexdigest()[:16]}...): "
                "may be a different factory hardware revision; verify before flashing."
            ])

    def test_short_input(self):
        with self.assertRaisesRegex(RuntimeError, "128 MiB"):
            builder.inspect_p0_bootloader(bytes(END))

    def verify(self, second="second", *, failed=False, layout=True, standalone=False, **changes):
        # Keep full P0 geometry but shrink EG slots for independent digest tests.
        eg = bytes(UNIT)
        refs = dict(EG_LEN=UNIT, EG_STOCK_SHA256=sha256(eg).hexdigest(),
                    PCNNP754_EG_OFF=8, PCNNP754_LEN=16,
                    PCNNP754_STOCK_SHA256=sha256(bytes(16)).hexdigest(),
                    RANK754_EG_OFF=32, RANK754_LEN=24,
                    RANK754_STOCK_SHA256=sha256(bytes(24)).hexdigest(),
                    STOCK_UNIT_SHA256={22: sha256(eg).hexdigest()})
        refs.update(changes)
        out = StringIO()
        with TemporaryDirectory() as folder, patch.multiple(builder, **refs):
            first = Path(folder) / "first"
            first.touch()
            other = Path(folder) / second if second else None
            if other:
                other.touch()
            args = Namespace(p0=None if standalone else first, p0_second=other, eg=first if standalone else None)
            raw = self.data if layout else self.data.copy()
            if not layout:
                raw[END - 1] = 0
            reads = [eg + bytes(2)] if standalone else [raw, raw]
            if second == "different":
                reads[1] = raw.copy()
                reads[1][-1] ^= 1
            with patch.object(Path, "read_bytes", side_effect=reads), redirect_stdout(out):
                if failed:
                    with self.assertRaises(SystemExit) as error:
                        cli.cmd_verify_dump(args)
                    self.assertEqual(error.exception.code, 1)
                else:
                    cli.cmd_verify_dump(args)
        report = json.loads(out.getvalue())
        self.assertIs(report["offline_build_allowed"], not failed)
        self.assertFalse(report["device_identity_verified"])
        return report

    def test_reject_fake_and_mismatched_reads(self):
        for other, same, hint in (("first", True, "EXACT SAME"), ("different", False, "Dual-read mismatch")):
            report = self.verify(other, failed=True)
            self.assertIs(report["dual_read_same_file_rejected"], same)
            self.assertFalse(report["dual_read_identical"])
            self.assertFalse(report["ready_for_auto_flash"])
            self.assertIn(hint, report["triage_hint"])

    def test_readiness_requires_every_gate(self):
        self.assertTrue(self.verify()["ready_for_auto_flash"])
        for field in ("EG_STOCK_SHA256", "PCNNP754_STOCK_SHA256", "RANK754_STOCK_SHA256", "STOCK_UNIT_SHA256"):
            with self.subTest(field=field):
                bad = {22: "bad"} if field == "STOCK_UNIT_SHA256" else "bad"
                self.assertFalse(self.verify(failed=True, **{field: bad})["ready_for_auto_flash"])
        for report, hint in ((self.verify(None), "Single-file"), (self.verify(layout=False), "Do NOT auto-flash")):
            self.assertFalse(report["ready_for_auto_flash"])
            self.assertIn(hint, report["triage_hint"])

    def test_standalone_with_trailer_is_offline_only(self):
        report = self.verify(None, standalone=True)
        self.assertTrue(report["trailer_stripped"])
        self.assertFalse(report["trailer_verified"])
        self.assertFalse(report["ready_for_auto_flash"])
        self.assertIn("Offline assembly only", report["triage_hint"])

    def test_eg_rejects_second_read_before_io(self):
        err = StringIO()
        with patch.object(sys, "argv", ["cli", "verify-dump", "--eg", "a", "--p0-second", "b"]), \
                redirect_stderr(err), self.assertRaises(SystemExit) as error:
            cli.main()
        self.assertEqual(error.exception.code, 2)
        self.assertIn("--p0-second requires --p0", err.getvalue())
