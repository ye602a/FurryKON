"""Synthetic icon slots, patch geometry and offline v6 replay."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

import furrykon_cli as cli
from furrykon_cli import OutputBatch, z5ii_builder as b


def chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data)))


def png(width, height, *, size=None, bits=12, pixels=None):
    header = struct.pack(">2I5B", width, height, 8, 0, 0, 0, 0)
    stream = zlib.compressobj(wbits=bits)
    raw = bytes((1 + width) * height) if pixels is None else pixels
    body = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", stream.compress(raw) + stream.flush()))
    if size:
        body += chunk(b"paDd", bytes(size - len(body) - 24))
    return body + chunk(b"IEND", b"")


class IconTests(unittest.TestCase):
    def setUp(self):
        # Relocate only the directory. Real icon IDs, slot sizes and pointers apply.
        table = patch.object(b, "ICON_TAB", 0)
        table.start()
        self.addCleanup(table.stop)
        self.buf = bytearray(24 * (max(s[0] for s in b.ICON_SPECS) + 1))
        for iid, _, _, w, h, capacity, bits in b.ICON_SPECS:
            struct.pack_into("<IIIIQ", self.buf, 24 * iid, 256, capacity, 0, 0, b.BASE_VA + len(self.buf))
            self.buf.extend(png(w, h, size=capacity, bits=bits))

    def test_all_shipped_icons_fit_and_match(self):
        names = {p.name for p in b.DEFAULT_ICONS_DIR.glob("*.png")}
        self.assertEqual(len(names), 4)
        before = len(self.buf)
        records = b.apply_icons(self.buf, b.DEFAULT_ICONS_DIR)
        self.assertEqual(len(self.buf), before)
        self.assertEqual({r["filename"] for r in records}, names)
        self.assertEqual({r["filename"]: r["sha256"] for r in records}, b.DEFAULT_ICON_SHA256)

    def test_malformed_streams(self):
        valid = png(72, 36)
        bad_crc = bytearray(valid)
        bad_crc[-13] ^= 1
        for data, message in (
            (bad_crc, "bad PNG CRC.*IDAT"),
            (valid[:-12], "missing IHDR, IDAT or IEND"),
            (valid[:-1], "truncated PNG chunk"),
            (valid + b"x", "trailing PNG"),
            (png(73, 36), "dimensions"),
            (png(1, 1, pixels=bytes(10000)), "scanline length"),
            (png(1, 1, pixels=bytes([5, 0])), "scanline filter"),
            (valid[:33] + chunk(b"IDAT", b"\x78\x9cgarbage") + valid[-12:], "deflate|scanline"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(RuntimeError, message):
                b.parse_png_meta(data)

    def test_slot_limits_before_write(self):
        _, _, name, w, h, limit, bits = b.ICON_SPECS[0]
        original = bytes(self.buf)
        with TemporaryDirectory() as folder:
            for raw, msg in ((png(w, h, size=limit + 1), "exceeds stock slot"),
                             (png(w - 1, h), "must be"),
                             (png(w, h, bits=bits + 1), "wbits")):
                (Path(folder) / name).write_bytes(raw)
                with self.assertRaisesRegex(RuntimeError, msg):
                    b.apply_icons(self.buf, Path(folder))
                self.assertEqual(self.buf, original)


class BuilderTests(unittest.TestCase):
    def test_bh02d_cave_delta(self):
        c, d = b.STAGE2C_BH02C_WORDS, b.STAGE2D_BH02D_WORDS
        start = b.STAGE2C_BH02C_CAVE_VA
        self.assertEqual((len(c), len(d)), (1507, 1634))
        self.assertEqual((start + 4 * len(c), start + 4 * len(d)), (0x401CC78C, 0x401CC988))
        self.assertLessEqual(start + 4 * len(d), 0x401D0000)
        changed = {start + 4 * i for i, (x, y) in enumerate(zip(c, d)) if x != y}
        self.assertEqual(changed, {0x401CB510, 0x401CB600, 0x401CC61C, 0x401CC694})
        digest = sha256(struct.pack("<1634I", *d)).hexdigest()
        self.assertEqual(digest, "84d7fdc5d1697e7eab2f69c4de1b041970225d7948f9780fbf88c308d1fe1713")
        self.assertEqual(digest, b.STAGE2D_BH02D_CAVE_SHA256)

    def test_bh02d_rejects_corruption_before_publishing(self):
        buf = bytearray(7 * b.NOR_UNIT)
        d = b.STAGE2D_BH02D_WORDS
        for words, message in ((d[:-1], "instruction count"), (d[:-1] + (0,), "hash mismatch")):
            with patch.object(b, "STAGE2D_BH02D_WORDS", words), self.assertRaisesRegex(RuntimeError, message):
                b.apply_stage2d_bh02d(buf, stock_eg=bytes(buf))
        # Validate the nested site even if the rest of Unit 28 belongs to another layer.
        with self.assertRaisesRegex(b.PatchConflictError, "stage2d_bh02d.*0x401c8c14"):
            b.apply_stage2d_bh02d(buf, stock_eg=bytes(buf))
        self.assertFalse(any(buf))

    def test_release_profiles(self):
        for profile, suffix, rank in (
            (None, "stage2d-bh02d", "g25_35"),
            ("z5ii-full", "stage2d-bh02d", "g25_35"),
            ("z5ii-full-g20_30", "stage2d-bh02d-g20_30", "g20_30"),
            ("z5ii-bh02c", "stage2c-bh02c", "g25_35"),
            ("z5ii-model-only", "model-only", None),
        ):
            flags = ["--profile", profile] if profile else []
            argv = ["cli", "build-z5ii", "--eg", "fixture", *flags]
            with (self.subTest(profile=profile), patch.object(sys, "argv", argv),
                  redirect_stdout(StringIO()), patch.object(cli, "OutputBatch") as batch,
                  patch("pcnnp_tools.assemble_release.assemble"), patch.object(b, "load_stock_eg_file"),
                  patch.object(b, "build_zplugin", return_value={}) as build):
                files = batch.return_value.__enter__.return_value.files
                files.__getitem__.side_effect = lambda path: path
                cli.main()
                args = build.call_args.kwargs
                self.assertEqual(args["profile"], profile or "z5ii-full")
                self.assertEqual(args["out_path"].name, f"z5ii-fursuit-v4_1-{suffix}-c120.zplugin")
                table = f"_designB_valopt_{rank}" if rank else ""
                self.assertEqual(args["rank_table_path"].name, f"rank_table_754_v3_3c{table}.bin")
                self.assertEqual(args["stage2c_bh02c"], profile == "z5ii-bh02c")
                self.assertEqual(args["stage2d_bh02d"], suffix.startswith("stage2d"))
                for key in ("stage2a", "stage2b_top32", "stage2b_roi"):
                    self.assertEqual(args[key], rank is not None)
                if profile is None:
                    sys.argv = ["cli", "build-z5ii", "--eg", "fixture", "--model-version", "v3.3c"]
                    cli.main()
                    self.assertEqual(build.call_args.kwargs["out_path"].name,
                                     f"z5ii-fursuit-v3_3c-{suffix}-c120.zplugin")
                if profile:
                    sys.argv = ["builder", "--eg", "fixture", "--out", "test.zplugin", *flags]
                    b.main()
                    for key in ("profile", "mode", "stage2a", "stage2b_top32", "stage2b_roi",
                                "stage2c_bh02c", "stage2d_bh02d"):
                        self.assertEqual(build.call_args.kwargs[key], args[key])

    def test_release_digests(self):
        self.assertEqual(b.RELEASE_DIGESTS["z5ii-full"], (
            "5ea6af5317c1ec0207bc86cf817efed193a99abe02dcda4dad6fa9926c844fed",
            "aebfaa5e4fbc2f3211aa97c56f13cb7fb0b63a4f7da601af1c9a7570c79e4ae0"))
        self.assertEqual(b.RELEASE_DIGESTS["z5ii-full-g20_30"], (
            "0fbe10fa3acfe133ff53d9e03417fce76d36cc1151f984b378e0478cd326185f",
            "a738c96f346dec6bb5fa04c6913e2553e911471e1eb70f7f4f50a2124658db9b"))
        self.assertEqual(b.RELEASE_DIGESTS["z5ii-bh02c"], (
            "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12",
            "bbd544c1cb81236ee8d43be96efe760b325f1cbac0d42a83d9c056ed5f4e9308"))

    def test_duplicate_profile_rejected(self):
        for main, prefix in ((cli.main, ["cli", "build-z5ii"]), (b.main, ["builder"])):
            for second in ("z5ii-full", "z5ii-bh02c"):
                argv = [*prefix, "--eg", "fixture", "--out", "test.zplugin",
                        "--profile", "z5ii-full", f"--profile={second}"]
                with self.subTest(argv=argv), patch.object(sys, "argv", argv), redirect_stderr(StringIO()) as err:
                    with self.assertRaises(SystemExit) as exc:
                        main()
                    self.assertEqual(exc.exception.code, 2)
                    self.assertIn("--profile may only be specified once", err.getvalue())

    def test_explicit_bh02d_stage(self):
        argv = ["builder", "--eg", "fixture", "--out", "test.zplugin"]
        flags = ["--stage2a", "--stage2b-roi", "--stage2d-bh02d"]
        with (patch.object(sys, "argv", argv + flags), redirect_stdout(StringIO()),
              patch.object(b, "build_zplugin", return_value={}) as build):
            b.main()
            args = build.call_args.kwargs
            self.assertIsNone(args["profile"])
            self.assertTrue(args["stage2d_bh02d"])
            self.assertFalse(args["stage2c_bh02c"])
        for extra in (["--mode", "full"], ["--stage2c-bh02c"], ["--stage2d-bh02d"]):
            with (patch.object(sys, "argv", argv + ["--profile", "z5ii-full"] + extra),
                  redirect_stderr(StringIO()), self.assertRaises(SystemExit)):
                b.main()

    def test_bh02d_profile_excludes_bh02c(self):
        args = dict(eg_path=Path("source"), out_path=Path("test.zplugin"), mode="full",
                    rank_table_path=Path("rank"), stage2a=True, stage2b_roi=True, stage2b_top32=True)
        with self.assertRaisesRegex(RuntimeError, "mutually exclusive"):
            b.build_zplugin(**args, stage2c_bh02c=True, stage2d_bh02d=True)
        for profile in ("z5ii-full", "z5ii-full-g20_30", "z5ii-bh02c"):
            with self.subTest(profile=profile), self.assertRaisesRegex(RuntimeError, "profile combination"):
                b.build_zplugin(**args, profile=profile, stage2c_bh02c=profile != "z5ii-bh02c",
                                stage2d_bh02d=profile == "z5ii-bh02c")

    def test_only_default_full_and_icons_match_live_golden(self):
        old, new = bytes(8), b"x" + bytes(7)
        icons = [{"filename": k, "sha256": v} for k, v in b.DEFAULT_ICON_SHA256.items()]
        with TemporaryDirectory() as folder, patch.object(b, "EG_LEN", len(old)), OutputBatch([]) as batch:
            ref = b.audit_and_pack(old, new, Path(folder) / "reference.zplugin", {}, batch, None, {0})
            digests = ref["eg_result_sha256"], ref["plugin_sha256"]
            for profile in b.RELEASE_DIGESTS:
                dest = Path(folder) / f"{profile}.zplugin"
                meta = {} if profile == "z5ii-model-only" else {"icons": icons}
                with self.subTest(profile=profile), patch.dict(b.RELEASE_DIGESTS, {profile: digests}):
                    info = b.audit_and_pack(old, new, dest, meta, batch, profile, {0})
                    self.assertTrue(info["offline_regression_verified"])
                    self.assertEqual(info["matches_live_verified_golden_eg"], profile == "z5ii-full")
                    self.assertEqual(info["matches_live_verified_golden_plugin"], profile == "z5ii-full")
                    self.assertFalse(dest.exists())
            icons[0]["sha256"] = "custom"
            info = b.audit_and_pack(old, new, Path(folder) / "custom.zplugin",
                                    {"icons": icons}, batch, "z5ii-full", {0})
            self.assertFalse(info["offline_regression_verified"])
            self.assertFalse(info["matches_live_verified_golden_eg"])
            self.assertFalse(info["matches_live_verified_golden_plugin"])

    def test_stage_write_geometry(self):
        extent = b.mksappatch.resolve_extent("z5ii", "nor-eg")
        self.assertEqual((extent.base, extent.length, extent.unit_size), (b.NOR_EG_BASE, b.EG_LEN, b.NOR_UNIT))
        self.assertEqual((extent.base, extent.unit_size), (0x160000, 65536))
        self.assertLessEqual(extent.base + extent.length, 1432 * extent.unit_size)
        spans = []

        def check(va, size, unit):
            off = va - b.BASE_VA
            self.assertGreaterEqual(off, 0)
            self.assertLessEqual(off + size, b.EG_LEN)
            for end in (off, off + size - 1):
                self.assertEqual((extent.base + end) // extent.unit_size, unit)
            spans.append((off, off + size))

        for va, _, _ in b.STAGE2A_PATCH1_WORDS + (b.STAGE2A_PATCH2_HOOK,):
            check(va, 4, 252)
        check(b.STAGE2B2_ROI_HOOK[0], 4, 256)
        for off, size, _, data in b.STAGE2B1_BA2_TOP32_SLICES:
            self.assertEqual(len(bytes.fromhex(data)), size)
            check(b.BASE_VA + off - extent.base, size, 500)
        # Two later hooks deliberately replace words in the Stage 2A trampoline.
        trampoline = b.STAGE2A_PATCH2_CAVE_VA
        nested = []
        for va, preimage, _ in b.STAGE2C_BH02C_HOOKS:
            if trampoline <= va < trampoline + 732:
                nested.append(va - trampoline)
                word = b.STAGE2A_PATCH2_WORDS[(va - trampoline) // 4]
                self.assertEqual(sha256(struct.pack("<I", word)).hexdigest()[:16], preimage)
            else:
                check(va, 4, 269)
        self.assertEqual(nested, [20, 724])
        self.assertEqual(len(b.STAGE2C_BH02C_HOOKS), 8)
        check(b.STAGE2C_BH02C_BSS_PATCH[0], 8, 22)
        for va, words, size, digest in (
            (b.STAGE2A_PATCH2_CAVE_VA, b.STAGE2A_PATCH2_WORDS, 732, b.STAGE2A_PATCH2_TRAMPOLINE_SHA256),
            (b.STAGE2B2_ROI_CAVE_VA, b.STAGE2B2_ROI_WORDS, 580, b.STAGE2B2_ROI_CAVE_SHA256),
            (b.STAGE2C_BH02C_CAVE_VA, b.STAGE2C_BH02C_WORDS, 6028, b.STAGE2C_BH02C_CAVE_SHA256),
        ):
            check(va, size, 28)
            raw = struct.pack(f"<{len(words)}I", *words)
            self.assertEqual(len(raw), size)
            self.assertEqual(sha256(raw).hexdigest(), digest)
        spans.sort()
        for (_, stop), (start, _) in zip(spans, spans[1:]):
            self.assertLessEqual(stop, start)
        self.assertFalse(any(start <= b.HOST_EYE_EXTENT_EG_OFF < stop for start, stop in spans))

    def test_mode6_patch_preserves_shared_extent(self):
        with patch.object(b, "HOST_EYE_EXTENT_EG_OFF", 0):
            buf = bytearray(b.STAGE2A_PATCH1_TAIL_GUARD[0] - b.BASE_VA + 4)
            with self.assertRaisesRegex(RuntimeError, "host eye extent"):
                b.apply_stage2a_patch1(buf)
            buf[0] = 8
            digest = sha256(bytes(4)).hexdigest()[:16]
            words = tuple((va, digest, word) for va, _, word in b.STAGE2A_PATCH1_WORDS)
            with patch.multiple(b, STAGE2A_PATCH1_WORDS=words,
                                STAGE2A_PATCH1_TAIL_GUARD=(b.STAGE2A_PATCH1_TAIL_GUARD[0], digest)):
                _, allowed = b.apply_stage2a_patch1(buf)
            self.assertEqual(len(allowed), 28)
            self.assertEqual(struct.unpack_from("<I", buf)[0], 8)

    def test_profiles_and_stage_dependencies(self):
        paths = dict(eg_path=Path("source"), out_path=Path("result.zplugin"))
        for flag in ("stage2a", "stage2b_top32", "stage2b_roi", "stage2c_bh02c", "stage2d_bh02d"):
            with self.assertRaisesRegex(RuntimeError, "model-only forbids"):
                b.build_zplugin(**paths, mode="model-only", **{flag: True})
        for stage in ("stage2c_bh02c", "stage2d_bh02d"):
            for present in ("stage2a", "stage2b_roi"):
                with self.assertRaisesRegex(ValueError, f"{stage} requires stage2a and stage2b_roi"):
                    b.build_zplugin(**paths, mode="full", **{stage: True, present: True})
        with self.assertRaisesRegex(RuntimeError, "profile combination"):
            b.build_zplugin(**paths, mode="full", profile="z5ii-full")

    def test_rank_gate_end_and_every_protected_tail_byte(self):
        stock = bytearray(48068)
        struct.pack_into("<3f", stock, 48024, .5, .5, .8)
        with TemporaryDirectory() as folder, patch.multiple(
                b, RANK754_EG_OFF=0, RANK754_STOCK_SHA256=sha256(stock).hexdigest()):
            path = Path(folder) / "rank"
            for offset in range(48035, 48068):
                with self.subTest(offset=offset):
                    changed = stock.copy()
                    changed[offset] ^= 1
                    path.write_bytes(changed)
                    buf = stock.copy()
                    if offset == 48035:  # Last gate byte, still a valid probability.
                        b.apply_rank_table_and_gates(buf, stock, path, None)
                        self.assertEqual(buf, changed)
                    else:  # Includes the 12 bytes before the anchor at 48048.
                        with self.assertRaisesRegex(RuntimeError, "header/tail mismatch"):
                            b.apply_rank_table_and_gates(buf, stock, path, None)
                        self.assertEqual(buf, stock)

    def test_low_gates_require_top32(self):
        raw = bytes(b.RANK754_LEN)
        with patch.multiple(b, RANK754_EG_OFF=0, RANK754_STOCK_SHA256=sha256(raw).hexdigest()):
            with self.assertRaisesRegex(RuntimeError, "Top-32"):
                b.apply_rank_table_and_gates(bytearray(raw), raw, None, ".25,.35,.8")
            info = b.apply_rank_table_and_gates(bytearray(raw), raw, None, ".25,.35,.8", stage2b_top32=True)
            self.assertEqual(info["final_gates"], [.25, .35, .8])

    def test_menu_rows_move_with_events(self):
        buf = bytearray(7 * 44 + 56)
        with patch.object(b, "MENU_TABLES", [("test", 0, 308, 42)]):
            with self.assertRaisesRegex(RuntimeError, "row5 mismatch"):
                b.apply_menu_reorder(buf)
            for i in range(7):
                buf[i * 44 + 43] = i
            struct.pack_into("<7I", buf, 5 * 44, 2046, 0, 0, 0, 0, 0x1693, 42)
            struct.pack_into("<7Q", buf, 308, *range(7))
            b.apply_menu_reorder(buf)
        order = (0, 5, 1, 2, 3, 4, 6)
        self.assertEqual(tuple(buf[43:308:44]), order)
        self.assertEqual(struct.unpack_from("<7Q", buf, 308), order)
        self.assertEqual(b.IMENU_ENUM_SLOT_NEW, [(b.IMENU_ENUM_SLOT_STOCK[i][0], j) for j, i in enumerate(order)])

    def test_replay_across_units_and_corruption(self):
        old = bytes(b.NOR_UNIT + 1)
        new = old[:-2] + b"xy"
        with TemporaryDirectory() as folder, patch.object(b, "EG_LEN", len(old)):
            dest = Path(folder) / "trial.zplugin"
            with OutputBatch([]) as batch:
                with self.assertRaisesRegex(RuntimeError, "unauthorized code edit"):
                    b.audit_and_pack(old, new, dest, {}, batch, None)
                info = b.audit_and_pack(old, new, dest, {}, batch, None, {65535, 65536})
                batch.publish()
            self.assertEqual(info["touched_phys_nor_units"], [22, 23])
            self.assertFalse(info["matches_live_verified_golden_plugin"])
            self.assertEqual(info["eg_result_sha256"], sha256(new).hexdigest())
            data = bytearray(dest.read_bytes())
            data[-1] ^= 1
            dest.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "replacement data SHA-256 mismatch"):
                b.mksappatch.verify_patch(dest, "z5ii", "nor-eg", bytes(32), old, new, fw_version=b.FW_C120)

    def test_release_digest_mismatch_never_publishes(self):
        profile = "z5ii-model-only"
        old, new = bytes(8), b"x" + bytes(7)
        expected = sha256(new).hexdigest()
        with TemporaryDirectory() as folder, patch.object(b, "EG_LEN", len(old)):
            dest = Path(folder) / "release.zplugin"
            dest.write_bytes(b"previous")
            for digest, message in (("bad", "EG SHA-256"), (expected, "plugin SHA-256")):
                with patch.dict(b.RELEASE_DIGESTS, {profile: (digest, "bad")}), \
                        self.assertRaisesRegex(RuntimeError, message), OutputBatch([]) as batch:
                    b.audit_and_pack(old, new, dest, {}, batch, profile, {0})
                    batch.publish()
                self.assertEqual(dest.read_bytes(), b"previous")
                self.assertEqual(list(Path(folder).iterdir()), [dest])

    def test_calibration_boundary_rejected_before_packing(self):
        # Scale the unit to one byte to exercise the first forbidden unit cheaply.
        old = bytes(1432 - 22 + 1)
        new = old[:-1] + b"x"
        with TemporaryDirectory() as folder, patch.multiple(b, NOR_UNIT=1, EG_LEN=len(old)), OutputBatch([]) as batch:
            with self.assertRaisesRegex(RuntimeError, "NOR unit 1432 outside"):
                b.audit_and_pack(old, new, Path(folder) / "trial.zplugin", {}, batch, None, {len(old) - 1})
