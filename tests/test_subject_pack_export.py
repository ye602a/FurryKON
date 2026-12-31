# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Tests for clean-room RFC v0.2 subject-pack export and BH-02d Rev 3 vectors."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]

V33C_WEIGHTS_SHA256 = "6a2587432dae0c773636a6505bc91e03975f4e125231402e2068735d997d1aa7"
V41_WEIGHTS_SHA256 = "cc1b0fdcd1cd10a3fc4b6c898e2c60855a80dd42bf35f87b205e9b6defdeb0ba"
RANK_JSON_SHA256 = "364788fbe86fc7e02cc0408900295df8ea394f2b50c76e83d344d8a5d636a9f9"


class SubjectPackExportTests(unittest.TestCase):
    def _run_export(self, model_version: str, expected_weights_sha256: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "ye602a.furrykon"
            res = subprocess.run(
                [
                    sys.executable,
                    "furrykon_cli.py",
                    "export-subject-pack",
                    "--model-version",
                    model_version,
                    "--out",
                    str(out_dir),
                    "--emit-zsp2",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

            weights = (out_dir / "WEIGHTS.F16").read_bytes()
            self.assertEqual(len(weights), 1_506_336)
            self.assertEqual(hashlib.sha256(weights).hexdigest(), expected_weights_sha256)

            rank_raw = (out_dir / "RANK.JSON").read_bytes()
            self.assertNotIn(b"\r", rank_raw)
            self.assertEqual(hashlib.sha256(rank_raw).hexdigest(), RANK_JSON_SHA256)

            subject_doc = json.loads((out_dir / "SUBJECT.JSON").read_text("utf-8"))
            self.assertEqual(subject_doc["id"], "ye602a.furrykon")
            self.assertEqual(subject_doc["template"], "pcnnp754-v1")
            self.assertEqual(subject_doc["name"]["zh-CN"], "兽装")
            self.assertEqual(subject_doc["minimum_capabilities"], ["bh02d", "min_eye_px_2", "rank_sidecar"])
            self.assertEqual(subject_doc["enhanced_capabilities"], ["coproc_top32", "dynamic_roi", "hud_icon"])

            focus_doc = json.loads((out_dir / "FOCUS.JSON").read_text("utf-8"))
            self.assertEqual(focus_doc["scene"], "vehicle")
            self.assertEqual(focus_doc["style"], "standard")

            source_doc = json.loads((out_dir / "SOURCE.JSON").read_text("utf-8"))
            self.assertEqual(source_doc["schema"], 2)
            self.assertEqual(source_doc["weights"]["weights_sha256"], expected_weights_sha256)
            for key in ("weights", "rank_curves", "config", "icon", "runtime_code"):
                self.assertIsNotNone(source_doc[key], key)

            icon_png = (out_dir / "ICON.PNG").read_bytes()
            self.assertTrue(icon_png.startswith(b"\x89PNG\r\n\x1a\n"))
            w, h, bit_depth, color_type = struct.unpack(">IIBB", icon_png[16:26])
            self.assertEqual((w, h, bit_depth, color_type), (32, 32, 1, 0))

            for fname, dims in (
                ("menu_72x36.png", (72, 36)),
                ("imenu_64x32.png", (64, 32)),
                ("hud_fill_24x32.png", (24, 32)),
                ("hud_outline_28x36.png", (28, 36)),
            ):
                raw = (out_dir / "icons" / "native" / fname).read_bytes()
                self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
                nw, nh = struct.unpack(">II", raw[16:24])
                self.assertEqual((nw, nh), dims, fname)

            zsp2 = (out_dir / "S01.ZSP").read_bytes()
            self.assertEqual(len(zsp2), 1_506_592)
            magic, ver, model, nbytes, param_crc, id_key, scene, style, opts, _, parts = struct.unpack_from(
                "<4sHHIII4BI", zsp2, 0
            )
            self.assertEqual(magic, b"ZSP2")
            self.assertEqual((ver, model, nbytes), (2, 754, 1_506_336))
            self.assertEqual(param_crc, zlib.crc32(weights) & 0xFFFFFFFF)
            self.assertEqual(id_key, 0x6FD05601)
            self.assertEqual((scene, style, opts, parts), (3, 0, 0x0F, 0x000280D0))
            hdr_crc = struct.unpack_from("<I", zsp2, 252)[0]
            self.assertEqual(hdr_crc, zlib.crc32(zsp2[:252]) & 0xFFFFFFFF)
            self.assertEqual(zsp2[256:], weights)

    def test_export_v33c_exact_physical_sha256(self):
        self._run_export("v3.3c", V33C_WEIGHTS_SHA256)

    def test_export_v41_exact_physical_sha256(self):
        self._run_export("v4.1", V41_WEIGHTS_SHA256)

    def test_bh02d_vectors_v12_complete_per_frame_steps(self):
        vec_path = ROOT / "strategies" / "bh-02d" / "bh02d_rfc_v02_test_vectors.json"
        raw = vec_path.read_bytes()
        self.assertNotIn(b"\r", raw)
        doc = json.loads(raw.decode("utf-8"))
        self.assertEqual(doc["version"], "1.2.0")
        self.assertEqual(doc["license"], "GPL-3.0-only OR CC-BY-NC-SA-4.0")
        by_id = {s["id"]: s for s in doc["scenarios"]}
        self.assertEqual(len(by_id), 8)
        self.assertEqual(len(by_id["S4_head_motion_compensated_fast_pan"]["steps"]), 9)
        for sc in by_id["S5_dominance_hysteresis_1p8x_400001us"]["subcases"]:
            self.assertGreaterEqual(len(sc["steps"]), 3)
        for sc in by_id["S6_fallback_distance_64d2_le_25w2"]["subcases"]:
            self.assertEqual(len(sc["steps"]), 2)
        self.assertEqual(len(by_id["S7_manual_lock_next_prev_override_and_cancel"]["frames"]), 11)


if __name__ == "__main__":
    unittest.main()
