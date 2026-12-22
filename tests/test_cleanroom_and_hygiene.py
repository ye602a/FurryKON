"""Release tree checks, including untracked test sources."""
import ast
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import unittest

from tools import audit_cleanroom as audit

ROOT = Path(__file__).resolve().parents[1]


class HygieneTests(unittest.TestCase):
    def test_no_optimizable_checks(self):
        offenders = []
        for path in ROOT.rglob("*.py"):
            tree = ast.parse(path.read_text("utf-8-sig"), filename=str(path))
            offenders.extend((str(path.relative_to(ROOT)), node.lineno)
                             for node in ast.walk(tree) if isinstance(node, ast.Assert))
        self.assertEqual(offenders, [])

    def test_optimized_audit(self):
        result = subprocess.run([sys.executable, "-O", "tools/audit_cleanroom.py"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[AUDIT PASSED]", result.stdout)

    def test_attributes_and_release_bytes(self):
        rules = (ROOT / ".gitattributes").read_text("utf-8").splitlines()
        for ext in ("json", "py", "md"):
            self.assertIn(f"*.{ext} text eol=lf", rules)
        self.assertIn("*.npz binary", rules)
        for name, digest in (
            ("weights_fp16.npz", "9969f802b70f797db61fadf1aaa467da5b5659d868c6a740b9f3590dbd2846ba"),
            ("designB_curves.json", "364788fbe86fc7e02cc0408900295df8ea394f2b50c76e83d344d8a5d636a9f9"),
        ):
            raw = (ROOT / "model/weights" / ("furrykon_754_v3_3c_" + name)).read_bytes()
            # Compressed streams can contain arbitrary byte pairs. Pin every byte.
            self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
            if name.endswith(".json"):
                self.assertNotIn(b"\r", raw)

    def test_public_credit_and_copy(self):
        for rel in ("README.md", "NOTICE.md", "studio/README.md", "studio/fpw_studio_ui.html"):
            self.assertIn("折纸千野", (ROOT / rel).read_text("utf-8"), rel)
        hardware = re.compile(r"\b(?:[gr]tx|geforce|radeon)\s*[- ]?\d{3,4}\b", re.I)
        studio = re.compile(r"(?<!FurryKON × )(?<!FurryKON x )FPW\s+Studio\b", re.I | re.ASCII)
        model_number = re.compile(r"(?<![a-z0-9])[2-5]0[5-9]0(?:\s*(?:ti|super))?(?![a-z0-9])", re.I)
        guid = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)
        self.assertRegex("FPW" + " Studio", studio)
        for valid in ("FurryKON × FPW Studio", "FurryKON x FPW Studio", "fpw_studio_ui.html", "z5ii_fpw_studio.py"):
            self.assertNotRegex(valid, studio)
        self.assertRegex("设备 " + "40" + "90", model_number)
        extensions = {".md", ".html", ".txt", ".py", ".json", ".cs", ".ps1", ".bat", ".vbs"}
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in extensions and path.name not in {".gitattributes", ".gitignore", "LICENSE"}:
                continue
            if path.resolve() == Path(audit.__file__).resolve():
                continue
            source = path.read_text("utf-8")
            self.assertNotRegex(source, hardware, str(path))
            if path.resolve() != Path(__file__).resolve():
                self.assertNotRegex(source, studio, str(path))
                self.assertNotRegex(guid.sub("", source), model_number, str(path))
            for label, pattern in audit.FORBIDDEN_TEXT_PATS:
                self.assertIsNone(pattern.search(source), f"{path}: {label}")

    def test_leak_detectors_enabled(self):
        rules = dict(audit.FORBIDDEN_TEXT_PATS)
        for label, probe in (
            ("local_user_path", "/".join(("", "home", "fixture"))),
            ("personal_path_marker", "One" + "Drive"),
            ("lan_192_168", ".".join(("192", "168", "0", "0"))),
            ("nikon_key_marker", "BEGIN " + "PRIVATE KEY"),
        ):
            self.assertRegex(probe, rules[label])
