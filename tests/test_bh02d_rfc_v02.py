"""Validation tests for the portable BH-02d RFC v0.2 preview bundle."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "af_strategies" / "bh02d_rfc_v02"
DUAL_SPDX = "GPL-3.0-only OR CC-BY-NC-SA-4.0"


class Bh02dRfcV02PreviewTests(unittest.TestCase):
    def test_bundle_files_spdx_and_lf(self):
        required = (
            "bh02d.h",
            "bh02d.c",
            "bh02d_rfc_v02_test_vectors.json",
            "bh02d_rfc_v02_test_vectors.json.license",
            "vectors.py",
            "rfc_v02.lock",
            "LICENSE-DUAL.md",
            "README.md",
        )
        for name in required:
            p = BUNDLE / name
            self.assertTrue(p.is_file(), f"missing {name}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r", raw, f"CRLF found in {name}")

        for code_name in ("bh02d.h", "bh02d.c", "vectors.py", "bh02d_rfc_v02_test_vectors.json.license"):
            text = (BUNDLE / code_name).read_text(encoding="utf-8")
            self.assertIn(DUAL_SPDX, text, f"missing dual SPDX in {code_name}")

    def test_vectors_schema_and_generator(self):
        vec_path = BUNDLE / "bh02d_rfc_v02_test_vectors.json"
        data = json.loads(vec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], "1.1.0")
        self.assertEqual(data["license"], DUAL_SPDX)
        ids = [s["id"].split("_")[0] for s in data["scenarios"]]
        self.assertEqual(ids, [f"S{i}" for i in range(1, 9)])

        res = subprocess.run(
            [sys.executable, str(BUNDLE / "vectors.py")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f"SPDX-License-Identifier: {DUAL_SPDX}", res.stdout)
        for i in range(1, 9):
            self.assertIn(f"PASS S{i}_", res.stdout)

    def test_optional_c11_vector_compile_when_rfc_header_provided(self):
        rfc_inc = os.environ.get("E7_RFC_INCLUDE")
        if not rfc_inc:
            self.skipTest("E7_RFC_INCLUDE not set (upstream e7_af_strategy_v0.h is not bundled)")
        header = Path(rfc_inc) / "e7_af_strategy_v0.h"
        self.assertTrue(header.is_file(), f"missing {header}")
        expected = ""
        for line in (BUNDLE / "rfc_v02.lock").read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                expected = s.split()[0]
                break
        actual = hashlib.sha256(header.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        self.assertEqual(actual, expected, "e7_af_strategy_v0.h SHA-256 mismatch vs rfc_v02.lock")
        cc = shutil.which("gcc") or shutil.which("clang")
        if not cc:
            self.skipTest("No C compiler in PATH")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            gen = subprocess.run(
                [sys.executable, str(BUNDLE / "vectors.py")],
                capture_output=True,
                text=True,
                check=True,
            )
            harness = td_path / "test_vectors.c"
            harness.write_text(gen.stdout, encoding="utf-8")
            exe = td_path / ("test_vectors.exe" if os.name == "nt" else "test_vectors")
            subprocess.run(
                [
                    cc,
                    "-std=c11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    f"-I{rfc_inc}",
                    f"-I{BUNDLE}",
                    str(harness),
                    str(BUNDLE / "bh02d.c"),
                    "-o",
                    str(exe),
                ],
                check=True,
            )
            out = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
            for i in range(1, 9):
                self.assertIn(f"PASS S{i}_", out.stdout)
