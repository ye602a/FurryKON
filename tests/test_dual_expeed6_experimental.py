"""Offline release checks for the Dual EXPEED 6 preview."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from experimental.dual_expeed6 import e6_ref_infer as e6
from tools import audit_cleanroom

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / "experimental/dual_expeed6"
EXPECTED = {
    "color": (5774656, 63716,
              "e60d65d8ccffe8879856dafe9557d434c3ce26038c8e536b23f6d0906991521b",
              "0d508f23431fd687021f1fe9e3b8a5cbc3b06f24320d9128b71e8ee2e039b925",
              "f41954f0a90f0583c7627dbf17db85af353d3f96fc6087373b934ca6a1a63578"),
    "gray": (7960768, 68498,
             "39a3abc685c18c9b4a1790e5bc60777a78d08b3d1a743fdcee105329775651d4",
             "b1d22fadd04437d31090be3c40be88b6288134dc5c286a4a5005681f4841a4a0",
             "3a9ffac8f2915ad2c5f269c40da7f508bf311ce7e2aa5b1f55657f4e077d8b32"),
}
# Synthetic frame candidate digests in orientation order 0, +90, -90.
GOLDEN = {
    "color": ("026b8f98918839846e66f7de58f5353a2a28f4de87baf8e7d62b56ed781d5217",
              "867e239f79e870843d336b613f5ae4dd27fa57aaf303f0b7f9b62d4369128528",
              "641d83acb006dea13e35e82e2412aa197ae86403bb24820348acc69bbbef45b5"),
    "gray": ("35b9203b97a8f1b6053e2993641c812a56d32dc48e2d152fcf4ebf52ab44dd9e",
             "4993425846e85937f57d14cbf5f6d686d7d6858240a715a19ac68870321e99e4",
             "0969df325df7b94fa8eeb83da962b60313fef984b32c98423ed693abeab821fa"),
}


def synthetic():
    y, x = np.indices((256, 384))
    return np.stack([x, y, x ^ y], axis=-1).astype(np.uint8)


class DualExpeed6Tests(unittest.TestCase):
    def cli(self, *args, success=True):
        result = subprocess.run([sys.executable, "-B", "-O", e6.__file__, *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if success else 2, result.stderr)
        return result.stdout

    def test_frozen_assets_and_streams(self):
        result = self.cli("verify")
        files = list((PREVIEW / "weights").iterdir())
        self.assertEqual(len(files), 4)
        for path in files:
            digest = audit_cleanroom.EXPECTED_CLEANROOM_SHA256[path.relative_to(ROOT).as_posix()]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            if path.suffix == ".json":
                self.assertNotIn(b"\r", path.read_bytes())
        for model, (mac, size, *hashes) in EXPECTED.items():
            net = e6.Cascade(model)
            self.assertTrue(all(a.dtype.kind in "iu" for a in net.arrays.values()))
            self.assertEqual(sum(map(len, net.streams.values())), size)
            self.assertEqual(len(net.streams["control"]), 40)
            for data, pin in zip(net.streams.values(), hashes, strict=True):
                self.assertIn(pin, result)
                self.assertEqual(hashlib.sha256(data).hexdigest(), pin)
            count = 0
            for name, desc in net.graph.items():
                for i, layer in enumerate(desc["layers"]):
                    h, w, _ = layer["output"]
                    count += net.arrays[f"{name}_{i:02d}_w"].size * h * w * desc.get("calls_max", 1)
            self.assertEqual(count, mac)
            self.assertEqual(net.spec["mac"], mac)

    def test_tamper_rejected_before_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "weights"
            shutil.copytree(PREVIEW / "weights", dest)
            for path in dest.iterdir():
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                model = "color" if "color" in path.name else "gray"
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    e6.Cascade(model, dest)
                path.write_bytes(original)

    def test_binary_and_header_exports(self):
        for model in EXPECTED:
            net = e6.Cascade(model)
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp)
                for fmt in ("bin", "c-header"):
                    self.cli("export", "--model", model, "--format", fmt, "--out-dir", dest)
                header = dest / f"e6_{model}_weights.h"
                text = header.read_text("ascii")
                self.assertTrue(text.startswith("#ifndef "))
                self.assertTrue(text.endswith("#endif\n"))
                for role, data in net.streams.items():
                    path = dest / net.spec["streams"][role]["name"]
                    self.assertEqual(path.read_bytes(), data)
                    pattern = (rf"static const uint8_t e6_{model}_{role}\[{len(data)}\] = \{{"
                               r"((?:\s*0x[0-9a-f]{2},)+)\s*\};")
                    match = re.search(pattern, text)
                    self.assertIsNotNone(match)
                    self.assertEqual(bytes.fromhex(match[1].replace("0x", "").replace(",", " ")), data)
                self.assertEqual(len(list(dest.iterdir())), 4)
                compiler = shutil.which("cc") or shutil.which("clang")
                if compiler:
                    subprocess.run([compiler, "-std=c99", "-fsyntax-only", "-x", "c", header], check=True)

    def test_no_overwrite_or_partial_write(self):
        for fmt, name in [("bin", "V32-Gray.bin"), ("c-header", "e6_gray_weights.h")]:
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp)
                path = dest / name
                path.write_bytes(b"unrelated")
                with self.assertRaisesRegex(ValueError, "already exists"):
                    e6.export("gray", fmt, dest)
                self.assertEqual(list(dest.iterdir()), [path])
                self.assertEqual(path.read_bytes(), b"unrelated")
                with patch.object(e6.os, "link", side_effect=FileExistsError):
                    with self.assertRaises(FileExistsError):
                        e6.export("color", fmt, dest)
                self.assertEqual(list(dest.iterdir()), [path])
        real_link = e6.os.link
        for fail_on in (2, 3):
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp)
                keep = dest / "keep.txt"
                keep.write_bytes(b"keep")
                calls = 0

                def flaky_link(src, dst):
                    nonlocal calls
                    calls += 1
                    if calls == fail_on:
                        raise OSError(f"simulated failure on link #{fail_on}")
                    return real_link(src, dst)

                with patch.object(e6.os, "link", side_effect=flaky_link):
                    with self.assertRaisesRegex(OSError, "simulated failure"):
                        e6.export("color", "bin", dest)
                self.assertEqual(list(dest.iterdir()), [keep])
                self.assertEqual(keep.read_bytes(), b"keep")
                e6.export("color", "bin", dest)
                self.assertEqual(len(list(dest.iterdir())), 4)
        with self.assertRaisesRegex(ValueError, "outside"):
            e6.export("color", "bin", PREVIEW)

    def test_three_stage_determinism(self):
        frame = synthetic()
        for model in EXPECTED:
            net = e6.Cascade(model)
            for angle, pin in zip((0, 90, -90), GOLDEN[model], strict=True):
                for level, threshold in (("low", 1), ("normal", -15), ("high", -31)):
                    with self.subTest(model=model, orientation=angle, sensitivity=level):
                        a = net.infer(frame, level, angle)
                        self.assertEqual(a, net.infer(frame, level, angle))
                        self.assertEqual(a["head_search_q"], threshold)
                        self.assertEqual(len(a["stage1"]), 4)
                        self.assertEqual(len(a["raw"]["6"]), 4)
                        self.assertEqual(len(a["raw"]["7"]), 2)
                        data = json.dumps([a["stage1"], a["raw"]], sort_keys=True).encode()
                        self.assertEqual(hashlib.sha256(data).hexdigest(), pin)
        y8 = ((frame.astype(np.int32) @ [77, 150, 29] + 128) >> 8).astype(np.uint8)
        self.assertEqual(net.infer(y8), net.infer(frame))

    def test_head_first_and_strong_eye(self):
        for model in EXPECTED:
            t = e6.Cascade(model).spec["thresholds_q"]
            head, eye = (0, 0, 100, 100), (20, 30, 40, 50)
            for shift in (16, 0, -16):
                score = t["strong_eye"] + shift
                heads = [(t["head"][1] + shift, head)]
                for q, target in [(score, ("eye", eye)), (score - 1, ("head", head))]:
                    hit = e6.signal(heads, [(q, eye)], t, shift, 1)
                    self.assertEqual(e6.select_target(hit, score), target)
                miss = e6.signal([(-16 + shift, head)], [(score, eye)], t, shift, 1)
                self.assertEqual(e6.select_target(miss, score), (None, None))
                outside = e6.signal(heads, [(score, (99, 99, 130, 130))], t, shift, 1)
                self.assertEqual(e6.select_target(outside, score), ("head", head))

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "Photo I/O requires Pillow")
    def test_photo_cli(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            source, vis, output = [Path(tmp) / f for f in ("input.png", "result.png", "out.json")]
            Image.fromarray(synthetic()).save(source)
            printed = self.cli("infer", "--model", "gray", "--orientation", "-90", "--image", source,
                               "--json-out", output, "--save-vis", vis)
            self.assertEqual(json.loads(printed), json.loads(output.read_bytes()))
            self.assertEqual(json.loads(printed)["orientation"], -90)
            with Image.open(vis) as saved:
                self.assertEqual(saved.size, (384, 256))
                saved.verify()

    def test_bad_arguments(self):
        for opt, value in (("--sensitivity", "other"), ("--orientation", "180"), ("--model", "other")):
            self.cli("infer", "--image", "unused", "--model", "gray", opt, value, success=False)
        net = e6.Cascade("color")
        for frame in (np.zeros((256, 384), np.uint8), synthetic().astype(np.int32), synthetic()[:2]):
            with self.assertRaises(ValueError):
                net.infer(frame)
        with self.assertRaises(ValueError):
            net.infer(synthetic(), orientation=1)
        with self.assertRaises(ValueError):
            net.infer(synthetic(), sensitivity="auto")

    def test_public_copy(self):
        owner = "ye" + "602"
        public_urls = (
            "https://github.com/" + owner + "a/OpenFurryAF-Data",
            "https://github.com/" + owner + "a/FurryKON",
            "https://github.com/" + owner + "a/Konestra-Z5II",
        )
        hw_markers = ("40" + "90", "30" + "60", "R" + "TX", "CU" + "DA", "NV" + "IDIA", "Open" + "CL")
        markers = (owner, "HA" + "NO", *hw_markers, "G" + ":\\", "192" + ".168.", "One" + "Drive")
        paths = [ROOT / "README.md", ROOT / "ROADMAP.md", Path(__file__), *PREVIEW.rglob("*")]
        for path in paths:
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.suffix == ".npz":
                with np.load(path, allow_pickle=False) as data:
                    text = "\n".join(data.files)
            else:
                text = path.read_text("utf8")
            for url in public_urls:
                text = text.replace(url, "")
            for marker in markers:
                self.assertNotIn(marker.lower(), text.lower(), str(path))
            for label, pattern in audit_cleanroom.FORBIDDEN_TEXT_PATS:
                self.assertIsNone(pattern.search(text), f"{path}: {label}")
            self.assertNotRegex(text, r"(?i)FPW\s*(?:数据集|模型|dataset|weights|training)")
        audit_text = (ROOT / "tools/audit_cleanroom.py").read_text("utf8").replace("08_" + "40" + "90", "")
        for marker in hw_markers:
            self.assertNotIn(marker.lower(), audit_text.lower(), "tools/audit_cleanroom.py")
        self.assertNotRegex(audit_text, r"(?i)FPW\s*(?:数据集|模型|dataset|weights|training)")
