"""B4-0 synthetic integration tests. No vendor files or LLVM required."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import furrykon_cli as cli
from furrykon_cli import z5ii_builder as builder
from sd_loader import build_sd_loader as sd


HOOK = 0x40D6DE54
SITE = HOOK - builder.BASE_VA
PTP = 0x40803F68
TAIL = PTP - builder.BASE_VA
PREFERRED = 0x401D0000
CAVE = PREFERRED - builder.BASE_VA
FLAG = "--with-sd-loader-ro"
LAYER = builder.PATCH_MANIFEST["layers"]["sd_loader_ro"]
IPU = LAYER["ipu_hooks"]


def stock_fixture(hooks=IPU):
    buf = bytearray(0xC20000)
    struct.pack_into("<3Q", buf, 0x8098, 0x8000, 0xF8000, 0x40168000)
    struct.pack_into("<I", buf, SITE, builder.encode_branch(HOOK, 0x40185D98, True))
    struct.pack_into("<I", buf, TAIL, 0x17FFFF05)
    for spec in hooks.values():
        struct.pack_into("<I", buf, int(spec["va"], 16) - builder.BASE_VA,
                         int(spec["expected_word"], 16))
    return bytes(buf)


class ObserverTests(unittest.TestCase):
    def test_image_contract(self):
        doc = json.loads(sd.IMAGE.read_bytes())
        raw = struct.pack(f"<{len(doc['words'])}I", *doc["words"])
        layer = builder.PATCH_MANIFEST["layers"]["sd_loader_ro"]
        self.assertEqual(doc["source_sha256"], sd.sources())
        self.assertEqual(sha256(raw).hexdigest(), layer["cave"]["sha256"])
        self.assertEqual(len(raw), layer["cave"]["size"])
        self.assertLessEqual(len(raw), 65536)
        self.assertIn("-DFK_SD_ENABLE_754_WRITE=0", doc["flags"])
        self.assertNotIn("-DFK_SD_HOST_SIM", doc["flags"])
        self.assertEqual(len(doc["elf"]), 2)
        self.assertEqual(doc["build_tag"], sd.build_tag(sd.sources()))
        self.assertIn(doc["build_tag"].encode() + b"\0", raw)
        self.assertIn(b"FurryKON v1.4.0-sd-ro\0", raw)
        self.assertEqual(raw[0x5040:0x5080], struct.pack("<II56x", 0x94F0, 1))
        self.assertNotEqual(doc["elf"][0]["sha256"], doc["elf"][1]["sha256"])
        for elf in doc["elf"]:
            self.assertEqual(set(elf["sections"]), {".text", ".rodata", ".ptp"})
            self.assertEqual(elf["relocations"], 0)
            self.assertEqual(elf["writable_bytes"], 0)
            self.assertEqual((elf["vector_saves"], elf["vector_restores"]), (32, 32))
            self.assertEqual(elf["symbols"]["fk_entry"], 0)
            self.assertNotIn("fk_simulate", elf["symbols"])
            table = struct.unpack_from("<15Q", raw, elf["symbols"]["fk_api"])
            self.assertEqual(table[:9], (0x40D3168C, 0x40D316CC, 0x40D32714, 0x40D32848,
                                          0x40185D98, 0x40187B18, 0x402E6A04, 0x402E6A64, 0x402E6BD4))
            self.assertEqual(table[9:11], (0xA04C59708, 0xA04C59740))
            self.assertNotIn(0xA013CC000, table)

    def test_vector_gate_rejects_missing_duplicate_or_wrong_slot(self):
        def bank(op):
            return "\n".join(f"{op} q{i}, [sp, #{16*i:#x}]" for i in range(32))

        valid = bank("str") + "\nbl 0x100 <fk_register>\n" + bank("ldr")
        sd.check_vectors(valid)
        for op in ("str", "ldr"):
            old = f"{op} q30, [sp, #0x1e0]"
            for new in ("", old + "\n" + old, f"{op} q30, [sp, #0x1f0]"):
                with self.subTest(op=op, new=new), self.assertRaisesRegex(ValueError, "stack coverage"):
                    sd.check_vectors(valid.replace(old, new))

    def test_opt_in_build_and_inverse(self):
        data = stock_fixture()
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            stock = root / "stock"
            stock.write_bytes(data)
            output = root / "b3.zplugin"
            stack.enter_context(patch.multiple(builder, EG_LEN=len(data), STOCK_UNIT_SHA256={},
                                               EG_STOCK_SHA256=sha256(data).hexdigest()))
            for fn in ("ui_targets", "apply_strings", "apply_icons", "apply_menu_reorder", "apply_imenu_reorder"):
                stack.enter_context(patch.object(builder, fn, return_value=[]))
            meta = builder.build_zplugin(eg_path=stock, mode="ui", out_path=output, with_sd_loader_ro=True)
            self.assertEqual(meta["mode"], "readonly_observer_b40")
            self.assertFalse(meta["live_camera_golden_verified"])
            report = json.loads(output.with_suffix(".zplugin.json").read_bytes())
            self.assertIs(report["sd_loader_writes_754"], False)
            self.assertIs(report["details"]["sd_loader_ro"]["writes_754"], False)
            self.assertFalse(meta["matches_live_verified_golden_plugin"])
            self.assertEqual(meta["touched_phys_nor_units"], [29, 128, 201, 214])
            self.assertEqual(meta["saphist2"]["revert_sha256"], sha256(data).hexdigest())
            self.assertEqual(meta["saphist2"]["units"], 4)
            self.assertIsNone(meta["bss_allocation"])
            patched = builder.replay_zplugin(output, data)
            self.assertEqual(struct.unpack_from("<I", patched, SITE)[0],
                             builder.encode_branch(HOOK, PREFERRED, True))
            detail = meta["details"]["sd_loader_ro"]
            self.assertEqual(sha256(patched[CAVE:CAVE+detail["cave_bytes"]]).hexdigest(), detail["sha256"])

    def test_pic_move_and_dual_guards(self):
        data = stock_fixture()
        original = bytearray(data)
        info, _ = builder.apply_sd_loader_ro(original, [], stock_eg=data)
        size = info["cave_bytes"]
        for i in (CAVE-64, CAVE, CAVE+65535, CAVE+65536+63):
            for stock_side in (True, False):
                with self.subTest(i=i, stock_side=stock_side):
                    parent, stock = bytearray(data), bytearray(data)
                    (stock if stock_side else parent)[i] = 0xAA
                    info, _ = builder.apply_sd_loader_ro(parent, [], stock_eg=stock)
                    va = int(info["cave_va"], 16)
                    self.assertNotEqual(va, PREFERRED)
                    self.assertEqual(va % 4096, 0)
                    off = va - builder.BASE_VA
                    def template(buf, start):
                        raw = buf[start:start+size]
                        raw[0x5068:0x5078] = bytes(16)
                        for _, resume in LAYER["cave"]["ipu_offsets"].values():
                            raw[resume:resume+4] = bytes(4)
                        return raw
                    self.assertEqual(template(parent, off), template(original, CAVE))
                    self.assertEqual(struct.unpack_from("<I", parent, SITE)[0],
                                     builder.encode_branch(HOOK, va, True))

    def test_b3_placement_and_branch(self):
        data = stock_fixture()
        layer = builder.PATCH_MANIFEST["layers"]["sd_loader_ro"]
        self.assertEqual(layer["ptp_hook"]["pre_sha256"], sha256(data[TAIL:TAIL+4]).hexdigest())
        symbols = json.loads(sd.IMAGE.read_bytes())["elf"][0]["symbols"]
        for va, branch in ((PREFERRED, 0x17E74426), (0x40196000, 0x17E65C26)):
            parent = bytearray(data)
            if va != PREFERRED:
                parent[CAVE:CAVE+65536] = b"\xaa" * 65536
            meta, allowed = builder.apply_sd_loader_ro(parent, [], stock_eg=data)
            off = va - builder.BASE_VA
            self.assertEqual(meta["cave_va"], hex(va))
            self.assertEqual(struct.unpack_from("<I", parent, TAIL)[0], branch)
            self.assertEqual(builder.branch_target(PTP, branch), va + symbols["fk_ptp_lookup"])
            self.assertEqual(struct.unpack_from("<8I4Q", parent, off + 0x5040),
                             (0x94F0, 1, 0, 0, 0, 0, 0, 0, 0, va + symbols["fk_ptp_check"],
                              va + symbols["fk_ptp_exec"], 0))
            observed = set()
            for key, spec in IPU.items():
                pc, word = int(spec["va"], 16), int(spec["expected_word"], 16)
                pos = pc - builder.BASE_VA
                observed.update(range(pos, pos+4))
                hook, resume = LAYER["cave"]["ipu_offsets"][key]
                link = word >> 26 == 0x25
                dest = builder.branch_target(pc, word) if link else pc+4
                self.assertEqual(struct.unpack_from("<I", parent, pos)[0],
                                 builder.encode_branch(pc, va+hook, link))
                self.assertEqual(struct.unpack_from("<I", parent, off+resume)[0],
                                 builder.encode_branch(va+resume, dest, False))
            self.assertEqual(allowed, observed | set(range(off, off+meta["cave_bytes"])) |
                             set(range(SITE, SITE+4)) | set(range(TAIL, TAIL+4)))

    def test_ipu_conflict_before_writes(self):
        for spec in IPU.values():
            for stock_side in (True, False):
                data = stock_fixture()
                stock, parent = bytearray(data), bytearray(data)
                (stock if stock_side else parent)[int(spec["va"], 16)-builder.BASE_VA] ^= 1
                before = bytes(parent)
                with self.assertRaises(builder.PatchConflictError):
                    builder.apply_sd_loader_ro(parent, [], stock_eg=stock)
                self.assertEqual(parent, before)

    def test_span_table(self):
        import re
        rows = [tuple(map(int, re.findall(r"\d+", line)))
                for line in (sd.ROOT/"src"/"fk_spans.inc").read_text().splitlines()]
        raw = b"".join(struct.pack("<3H", *row) for row in rows)
        self.assertEqual(sha256(raw).hexdigest(),
                         "7d6a5d53ab4832ce3d9425b9fe5ddbb2acf0d0a75eaeebdbff57d0ea2a8bdf20")
        self.assertEqual((len(rows), len(raw)), (1769, 10614))
        self.assertEqual(sum(n for n, _, _ in rows), 5658)
        self.assertEqual(sum(n*f*2 for n, _, f in rows), 111806)
        self.assertEqual(sum(n*s*2 for n, s, _ in rows), 1428744)
        doc = json.loads(sd.IMAGE.read_bytes())
        self.assertEqual(struct.pack(f"<{len(doc['words'])}I", *doc["words"]).count(raw), 1)

    def test_ptp_conflict_before_writes(self):
        options = dict(ui=False, model=False, rank=False, stage2a=False,
                       stage2b_top32=False, stage2b_roi=False,
                       stage2c_bh02c=False, stage2d_bh02d=False)
        for stock_side in (True, False):
            parent, stock = bytearray(stock_fixture()), bytearray(stock_fixture())
            (stock if stock_side else parent)[TAIL+3] ^= 0x80
            before = bytes(parent)
            builder.guard_targets(stock, parent, **options)
            with self.assertRaisesRegex(builder.PatchConflictError, "40803f68"):
                builder.guard_targets(stock, parent, with_sd_loader_ro=True, **options)
            with self.assertRaisesRegex(builder.PatchConflictError, "40803f68"):
                builder.apply_sd_loader_ro(parent, [], stock_eg=stock)
            self.assertEqual(parent, before)
        layer = builder.PATCH_MANIFEST["layers"]["sd_loader_ro"]
        with patch.dict(layer["ptp_hook"], pre_sha256="0"*64), self.assertRaises(builder.PatchConflictError):
            builder.apply_sd_loader_ro(bytearray(stock_fixture()), [], stock_eg=stock_fixture())
        with patch.dict(layer["cave"], check_offset=0), self.assertRaisesRegex(RuntimeError, "descriptor"):
            builder.apply_sd_loader_ro(bytearray(stock_fixture()), [], stock_eg=stock_fixture())

    def test_ptp_elf_offset_tamper(self):
        doc = json.loads(sd.IMAGE.read_bytes())
        doc["elf"][1]["symbols"]["fk_ptp_exec"] += 4
        data = stock_fixture()
        buf = bytearray(data)
        with patch.object(Path, "read_bytes", return_value=json.dumps(doc).encode()), \
                patch.object(sd, "sources", return_value=doc["source_sha256"]), \
                self.assertRaisesRegex(RuntimeError, "descriptor"):
            builder.apply_sd_loader_ro(buf, [], stock_eg=data)
        self.assertEqual(buf, data)

    def test_hook_conflict_before_writes(self):
        data = stock_fixture()
        buf = bytearray(data)
        buf[SITE] ^= 1
        before = bytes(buf)
        with self.assertRaisesRegex(builder.PatchConflictError, "40d6de54"):
            builder.apply_sd_loader_ro(buf, [], stock_eg=data)
        self.assertEqual(buf, before)

    def test_image_tamper_before_writes(self):
        data = stock_fixture()
        buf = bytearray(data)
        doc = json.loads(sd.IMAGE.read_bytes())
        doc["words"][0] ^= 1
        with patch.object(Path, "read_bytes", return_value=json.dumps(doc).encode()), \
                patch.object(sd, "sources", return_value=doc["source_sha256"]), \
                self.assertRaisesRegex(RuntimeError, "Cave hash"):
            builder.apply_sd_loader_ro(buf, [], stock_eg=data)
        self.assertEqual(buf, data)

    def test_cli_opt_in_only(self):
        for profile in builder.RELEASE_DIGESTS:
            for enabled in (False, True):
                extra = [FLAG] if enabled else []
                if enabled and profile == "z5ii-model-only":
                    extra.extend(["--no-ba2", "--no-ui"])
                with (self.subTest(profile=profile, enabled=enabled), redirect_stdout(StringIO()),
                      patch.object(cli, "OutputBatch") as batch,
                      patch("pcnnp_tools.assemble_release.assemble"),
                      patch.object(builder, "load_stock_eg_file"),
                      patch.object(builder, "build_zplugin", return_value={}) as build):
                    batch.return_value.__enter__.return_value.files.__getitem__.side_effect = lambda p: p
                    cli.main(["build-z5ii", "--eg", "stock", "--profile", profile, *extra])
                    args = build.call_args.kwargs
                    self.assertIs(args["with_sd_loader_ro"], enabled)
                    self.assertEqual("sd-ro-b2" in args["out_path"].name, enabled)

    def test_b41_dual_image_and_hooks(self):
        layer = builder.PATCH_MANIFEST["layers"]["sd_loader_b41"]
        doc = json.loads(sd.B41_IMAGE.read_bytes())
        ro = json.loads(sd.IMAGE.read_bytes())
        self.assertEqual(doc["source_sha256"], ro["source_sha256"])
        self.assertEqual(doc["flags"], sd.B41_FLAGS)
        self.assertIn("-DFK_SD_ENABLE_754_WRITE=1", doc["flags"])
        self.assertEqual(doc["build_tag"], sd.build_tag(sd.sources(), True))
        b41_raw = struct.pack(f"<{len(doc['words'])}I", *doc["words"])
        self.assertIn(b"FurryKON v1.4.0-sd-rw\0", b41_raw)
        self.assertNotIn("fk_hook_post", ro["elf"][0]["symbols"])
        stock = stock_fixture(layer["ipu_hooks"])
        for move in (False, True):
            parent = bytearray(stock)
            if move:
                parent[CAVE] = 1
            meta, _ = builder._apply_sd_loader(parent, [], stock, True)
            va = int(meta["cave_va"], 16)
            self.assertEqual(va != PREFERRED, move)
            self.assertTrue(meta["writes_754"])
            for name, hook in layer["ipu_hooks"].items():
                site = int(hook["va"], 16)
                word, = struct.unpack_from("<I", parent, site - builder.BASE_VA)
                self.assertEqual(builder.branch_target(site, word), va + layer["cave"]["ipu_offsets"][name][0])
        for name in ("take", "post", "service"):
            parent = bytearray(stock)
            parent[int(layer["ipu_hooks"][name]["va"], 16) - builder.BASE_VA] ^= 1
            saved = bytes(parent)
            with self.assertRaises(builder.PatchConflictError):
                builder._apply_sd_loader(parent, [], stock, True)
            self.assertEqual(saved, parent)

    def test_b41_flag_errors(self):
        flag = "--with-sd-loader-b41"
        for options in ([flag, flag], [flag, FLAG], [FLAG, flag]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                cli.main(["build-z5ii", "--eg", "stock", *options])
            self.assertEqual(exc.exception.code, 2)

    def test_duplicate_and_z8_refused(self):
        for main, prefix, options in ((cli.main, ["cli", "build-z5ii"], [FLAG, FLAG]),
                                      (builder.main, ["builder"], [FLAG, FLAG]),
                                      (cli.main, ["cli", "build-z8-plugin"], [FLAG])):
            argv = [*prefix, "--eg", "stock", "--out", "unused.zplugin", *options]
            with (patch.object(sys, "argv", argv), redirect_stderr(StringIO()) as error,
                  self.assertRaises(SystemExit) as exc):
                main()
            self.assertEqual(exc.exception.code, 2)
            self.assertIn(FLAG, error.getvalue())

    def test_prepare_z5ii_sd_cli(self):
        import zlib

        payload = bytearray(1_540_550)
        mask = cli._load_z5ii_sd_mutable_mask()
        # Write a valid non-zero FP16 value (1.0 = 0x3C00) into the first mutable halfword.
        first_mut = int(next(i for i, m in enumerate(mask) if m))
        struct.pack_into("<H", payload, first_mut, 0x3C00)
        # Skeleton digest for our all-zero fixed-span synthetic fixture:
        synth_skel = sha256(bytes(1_540_550)).hexdigest()

        def pack_z8m1(body: bytes) -> bytes:
            hdr = struct.pack("<4s8I24x", b"Z8M1", 1, 4, 0, len(body), zlib.crc32(body) & 0xFFFFFFFF, 0, 0xB0, 754)
            return hdr + struct.pack("<I", zlib.crc32(hdr) & 0xFFFFFFFF) + body

        good = pack_z8m1(bytes(payload))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            z8m1_file = root / "custom.bin"
            z8m1_file.write_bytes(good)
            sd_out = root / "sd_custom"
            out_buf = StringIO()
            with patch("pcnnp_tools.assemble_release.STOCK_754_IMMUTABLE_SKELETON_SHA256", synth_skel), \
                 redirect_stdout(out_buf):
                cli.main(["prepare-z5ii-sd", "--z8m1", str(z8m1_file), "--out-dir", str(sd_out)])
            rep = json.loads(out_buf.getvalue())
            self.assertEqual(rep["req_byte"], "3")
            self.assertEqual(rep["model_kind"], "custom_same_skeleton")
            self.assertEqual((sd_out / "FURRYKON" / "Z5II.REQ").read_bytes(), b"3")
            self.assertEqual((sd_out / "FWEXT" / "PCNNP754.BIN").read_bytes(), good)

            # Explicit --req 1 on unknown SHA must be refused.
            with patch("pcnnp_tools.assemble_release.STOCK_754_IMMUTABLE_SKELETON_SHA256", synth_skel), \
                 self.assertRaises(SystemExit) as exc:
                cli.main(["prepare-z5ii-sd", "--z8m1", str(z8m1_file), "--req", "1", "--out-dir", str(root / "sd_bad_req")])
            self.assertIn("--req 3", str(exc.exception))

            # Invalid FP16 NaN in mutable span must be refused.
            bad_fp16 = bytearray(payload)
            struct.pack_into("<H", bad_fp16, first_mut, 0x7E00)
            bad_fp16_file = root / "bad_fp16.bin"
            bad_fp16_file.write_bytes(pack_z8m1(bytes(bad_fp16)))
            with patch("pcnnp_tools.assemble_release.STOCK_754_IMMUTABLE_SKELETON_SHA256", synth_skel), \
                 self.assertRaises(SystemExit) as exc:
                cli.main(["prepare-z5ii-sd", "--z8m1", str(bad_fp16_file), "--out-dir", str(root / "sd_bad_fp16")])
            self.assertIn("Invalid FP16", str(exc.exception))

            # Corrupt immutable skeleton byte must be refused.
            bad_skel = bytearray(payload)
            bad_skel[0] ^= 1
            bad_skel_file = root / "bad_skel.bin"
            bad_skel_file.write_bytes(pack_z8m1(bytes(bad_skel)))
            with patch("pcnnp_tools.assemble_release.STOCK_754_IMMUTABLE_SKELETON_SHA256", synth_skel), \
                 self.assertRaises(SystemExit) as exc:
                cli.main(["prepare-z5ii-sd", "--z8m1", str(bad_skel_file), "--out-dir", str(root / "sd_bad_skel")])
            self.assertIn("skeleton mismatch", str(exc.exception))

            # --safe-flag writes empty SAFE.FLAG only and warns if present during normal staging.
            safe_out = root / "sd_safe"
            out_buf = StringIO()
            with redirect_stdout(out_buf):
                cli.main(["prepare-z5ii-sd", "--safe-flag", "--out-dir", str(safe_out)])
            self.assertEqual((safe_out / "SAFE.FLAG").read_bytes(), b"")
            out_buf = StringIO()
            with patch("pcnnp_tools.assemble_release.STOCK_754_IMMUTABLE_SKELETON_SHA256", synth_skel), \
                 redirect_stdout(out_buf):
                cli.main(["prepare-z5ii-sd", "--z8m1", str(z8m1_file), "--out-dir", str(safe_out)])
            warn_rep = json.loads(out_buf.getvalue())
            self.assertEqual(warn_rep["existing_safe_flags"], ["SAFE.FLAG"])
            self.assertTrue((safe_out / "SAFE.FLAG").is_file())

            # Custom-named Z8M1 produced by assemble() must be read dynamically (not hardcoded V3.3C filename).
            fake_eg = bytearray(builder.EG_LEN)
            fake_eg_file = root / "fake_eg.bin"
            fake_eg_file.write_bytes(fake_eg)
            custom_weights = root / "custom_v4.npz"
            custom_weights.write_bytes(b"placeholder")
            def fake_assemble(model_args, sub_batch):
                p_z8m1 = model_args.out_dir / "PCNNP754_CUSTOM_V4.BIN"
                sub_batch.stage(p_z8m1).write_bytes(good)
                return {"assembled": {"model_z8m1": {"path": str(p_z8m1)}}}
            sd_dyn = root / "sd_dyn"
            out_buf = StringIO()
            with patch.object(builder, "load_stock_eg_file", return_value=bytes(fake_eg)), \
                 patch("pcnnp_tools.assemble_release.assemble", side_effect=fake_assemble), \
                 patch("pcnnp_tools.assemble_release.STOCK_754_IMMUTABLE_SKELETON_SHA256", synth_skel), \
                 redirect_stdout(out_buf):
                cli.main(["prepare-z5ii-sd", "--eg", str(fake_eg_file), "--weights", str(custom_weights),
                          "--out-dir", str(sd_dyn)])
            dyn_rep = json.loads(out_buf.getvalue())
            self.assertEqual(dyn_rep["req_byte"], "3")
            self.assertEqual((sd_dyn / "FWEXT" / "PCNNP754.BIN").read_bytes(), good)

            # Writing inside repository must be refused.
            with self.assertRaises(SystemExit) as exc:
                cli.main(["prepare-z5ii-sd", "--safe-flag", "--out-dir", str(cli.REPO_ROOT / "tmp_forbidden_sd")])
            self.assertIn("inside the repository", str(exc.exception).lower())
