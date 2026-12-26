"""B2/B3 synthetic integration tests. No vendor files or LLVM required."""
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


def stock_fixture():
    buf = bytearray(0xC20000)
    struct.pack_into("<3Q", buf, 0x8098, 0x8000, 0xF8000, 0x40168000)
    struct.pack_into("<I", buf, SITE, builder.encode_branch(HOOK, 0x40185D98, True))
    struct.pack_into("<I", buf, TAIL, 0x17FFFF05)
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
        self.assertIn(b"FurryKON v1.3.0-b3.1-ro\0", raw)
        self.assertEqual(raw[0x1640:0x1680], struct.pack("<II56x", 0x94F0, 1))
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
            self.assertEqual(meta["mode"], "readonly_observer_b3")
            self.assertFalse(meta["live_camera_golden_verified"])
            report = json.loads(output.with_suffix(".zplugin.json").read_bytes())
            self.assertIs(report["sd_loader_writes_754"], False)
            self.assertIs(report["details"]["sd_loader_ro"]["writes_754"], False)
            self.assertFalse(meta["matches_live_verified_golden_plugin"])
            self.assertEqual(meta["touched_phys_nor_units"], [29, 128, 214])
            self.assertEqual(meta["saphist2"]["revert_sha256"], sha256(data).hexdigest())
            self.assertEqual(meta["saphist2"]["units"], 3)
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
                    self.assertEqual(parent[off:off+0x1668], original[CAVE:CAVE+0x1668])
                    self.assertEqual(parent[off+0x1678:off+size], original[CAVE+0x1678:CAVE+size])
                    self.assertEqual(struct.unpack_from("<I", parent, SITE)[0],
                                     builder.encode_branch(HOOK, va, True))

    def test_b3_placement_and_branch(self):
        data = stock_fixture()
        layer = builder.PATCH_MANIFEST["layers"]["sd_loader_ro"]
        self.assertEqual(layer["ptp_hook"]["pre_sha256"], sha256(data[TAIL:TAIL+4]).hexdigest())
        symbols = json.loads(sd.IMAGE.read_bytes())["elf"][0]["symbols"]
        for va, branch in ((PREFERRED, 0x17E735A6), (0x40196000, 0x17E64DA6)):
            parent = bytearray(data)
            if va != PREFERRED:
                parent[CAVE:CAVE+65536] = b"\xaa" * 65536
            meta, allowed = builder.apply_sd_loader_ro(parent, [], stock_eg=data)
            off = va - builder.BASE_VA
            self.assertEqual(meta["cave_va"], hex(va))
            self.assertEqual(struct.unpack_from("<I", parent, TAIL)[0], branch)
            self.assertEqual(builder.branch_target(PTP, branch), va + symbols["fk_ptp_lookup"])
            self.assertEqual(struct.unpack_from("<8I4Q", parent, off + 0x1640),
                             (0x94F0, 1, 0, 0, 0, 0, 0, 0, 0, va + symbols["fk_ptp_check"],
                              va + symbols["fk_ptp_exec"], 0))
            self.assertEqual(allowed, set(range(off, off+meta["cave_bytes"])) |
                             set(range(SITE, SITE+4)) | set(range(TAIL, TAIL+4)))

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
