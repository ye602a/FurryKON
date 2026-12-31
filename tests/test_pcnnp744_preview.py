# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Clean-room tests for experimental zero-hook FurryKON-744 v2 weights & packager."""
from __future__ import annotations

import hashlib
import json
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model" / "src"))

from pcnnp_tools.pack_744 import (  # noqa: E402
    ACTIVE_GROUPS_744,
    PHYSICAL_BYTES_744,
    ZSP2_TOTAL_BYTES_744,
    load_clean_744_npz,
    npz_to_weights_f16_744,
)

EXPECTED_VARIANTS = {
    "hbal": {
        "npz": ROOT / "model" / "weights" / "furrykon_744_v2_swa_hbal_weights_fp16.npz",
        "npz_sha256": "044db71a5ac51571913e22f1d6b21c166a775ee0d1ab274a9c100d069c6a160b",
        "weights_crc32": "2f706975",
    },
    "cal": {
        "npz": ROOT / "model" / "weights" / "furrykon_744_v2_swa_cal_weights_fp16.npz",
        "npz_sha256": "8e702e54c7ca5f7d1931ba0f3ff98bb3a5ebc190d2e11ca0cd847aec577168b5",
        "weights_crc32": "e925df4a",
    },
}


class Pcnnp744PreviewTests(unittest.TestCase):
    def test_cleanroom_npz_integrity_and_zero_subnormals(self) -> None:
        for variant, spec in EXPECTED_VARIANTS.items():
            npz_path = spec["npz"]
            self.assertTrue(npz_path.is_file(), f"missing {npz_path}")
            self.assertEqual(hashlib.sha256(npz_path.read_bytes()).hexdigest(), spec["npz_sha256"], variant)
            weights = load_clean_744_npz(npz_path)
            self.assertEqual(len(weights), ACTIVE_GROUPS_744 * 2, variant)
            for k, arr in weights.items():
                bits = arr.view(np.uint16)
                exp = (bits >> 10) & 0x1F
                man = bits & 0x3FF
                self.assertEqual(int(np.count_nonzero(exp == 31)), 0, f"{variant}:{k} NaN/Inf")
                self.assertEqual(int(np.count_nonzero((exp == 0) & (man != 0))), 0, f"{variant}:{k} subnormal")

            f16 = npz_to_weights_f16_744(npz_path)
            self.assertEqual(len(f16), PHYSICAL_BYTES_744, variant)
            self.assertEqual(f"{zlib.crc32(f16) & 0xFFFFFFFF:08x}", spec["weights_crc32"], variant)

    def test_cli_export_744_subject_pack_and_zsp2(self) -> None:
        for variant, spec in EXPECTED_VARIANTS.items():
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = pathlib.Path(tmp) / f"pcnnp744_{variant}"
                res = subprocess.run(
                    [
                        sys.executable,
                        "furrykon_cli.py",
                        "export-744-pack",
                        "--variant",
                        variant,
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
                self.assertEqual(len(weights), PHYSICAL_BYTES_744)
                self.assertEqual(f"{zlib.crc32(weights) & 0xFFFFFFFF:08x}", spec["weights_crc32"])

                subj = json.loads((out_dir / "SUBJECT.JSON").read_text("utf-8"))
                self.assertEqual(subj["id"], "ye602a.furrykon")
                self.assertEqual(subj["template"], "pcnnp744-v1")
                self.assertEqual(subj["minimum_capabilities"], [])
                self.assertEqual(subj["enhanced_capabilities"], ["hud_icon"])

                focus = json.loads((out_dir / "FOCUS.JSON").read_text("utf-8"))
                self.assertEqual(focus["scene"], "wildlife")
                self.assertEqual(focus["style"], "standard")

                zsp2 = (out_dir / "S01.ZSP").read_bytes()
                self.assertEqual(len(zsp2), ZSP2_TOTAL_BYTES_744)
                magic, ver, model, nbytes, param_crc, id_key, scene, style, opts, _, parts = struct.unpack_from(
                    "<4sHHIII4BI", zsp2, 0
                )
                self.assertEqual(magic, b"ZSP2")
                self.assertEqual((ver, model, nbytes), (2, 744, PHYSICAL_BYTES_744))
                self.assertEqual(param_crc, zlib.crc32(weights) & 0xFFFFFFFF)
                self.assertEqual(id_key, 0x6FD05601)
                self.assertEqual((scene, style, opts, parts), (0, 0, 0x0F, 0))
                hdr_crc = struct.unpack_from("<I", zsp2, 252)[0]
                self.assertEqual(hdr_crc, zlib.crc32(zsp2[:252]) & 0xFFFFFFFF)
                self.assertEqual(zsp2[256:], weights)


if __name__ == "__main__":
    unittest.main()
