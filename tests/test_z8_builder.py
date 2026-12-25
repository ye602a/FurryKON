"""Z8 C 3.11 contract, UI and composition checks on synthetic data only."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import furrykon_cli as cli
from furrykon_cli import z8_builder as z


def span(off, data):
    return dict(eg_offset=hex(off), size=len(data), stock_sha256=sha256(data).hexdigest())


class ContractTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual((z.EG_LEN, z.FW_C311, z.NOR_EG_BASE), (81807709, 0x3000B, 0x160000))
        self.assertEqual(z.NOR["safe_units_inclusive"], [22, 1431])
        self.assertFalse(z.PATCH_MANIFEST["future"]["enabled"])
        self.assertEqual(z.PATCH_MANIFEST["bss"]["upward_pages"], 2)
        self.assertEqual(z._offset(z.LAYERS["model_754"]), 0x2450000)
        self.assertEqual(z._offset(z.LAYERS["rank_table_754"]), 0x1E16FA8)
        ranges = []
        for name, item in z._targets(True, True):
            sl = z._span(item)
            self.assertEqual(z._va(sl.start), int(item["va"], 16), name)
            self.assertLessEqual(sl.stop, z.EG_LEN)
            self.assertEqual(len(bytes.fromhex(item.get("pre_sha256") or item["stock_sha256"])), 32)
            ranges.append((sl.start, sl.stop))
        ranges.sort()
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])))
        self.assertEqual(set(z.RELEASE_DIGESTS), {"z8-full", "z8-full-g20_30", "z8-core", "z8-model-only"})
        for hashes in z.RELEASE_DIGESTS.values():
            self.assertEqual([len(bytes.fromhex(h)) for h in hashes], [32, 32])

    def test_ba2_slices_match_clean_room_replacements(self):
        self.assertEqual(len(z.BA2["slices"]), 14)
        self.assertEqual(sum(s["size"] for s in z.BA2["slices"]), 201)
        for item, (nor, size, pre, value) in zip(z.BA2["slices"], z.STAGE2B1_BA2_TOP32_SLICES, strict=True):
            self.assertEqual((z._offset(item) + 0x170000, item["size"], item["pre_sha256"]), (nor, size, pre))
            self.assertEqual(z._unit(z._offset(item)), 499)
            self.assertEqual(len(bytes.fromhex(value)), size)

    def test_icons_fit(self):
        icons = z.LAYERS["ui_icons"]["icons"]
        self.assertEqual([s["id"] for s in icons], ["0x1681", "0x168f", "0x168d", "0x168e"])
        for icon in icons:
            data = (z.DEFAULT_ICONS_DIR / icon["filename"]).read_bytes()
            self.assertLessEqual(len(data), icon["png"]["size"])
            self.assertEqual(sha256(data).hexdigest(), icon["default_sha256"])
            self.assertEqual(z.parse_png_meta(data), (icon["width"], icon["height"], 8, 0, icon["wbits"]))

    def test_rank_fallback(self):
        safe = "rank_table_754_v3_3c.bin"
        self.assertEqual(z.rank_filename("z8-model-only", False), safe)
        for profile, gate in (("z8-core", "g25_35"), ("z8-full", "g25_35"), ("z8-full-g20_30", "g20_30")):
            self.assertIn(gate, z.rank_filename(profile, False))
            self.assertEqual(z.rank_filename(profile, True), safe)

    def test_string_windows_preserve_all_other_strings_and_sentinel(self):
        strings = z.LAYERS["ui_strings"]
        for spec in strings["windows"]:
            lang = spec["lang"]
            borrow = spec["borrow_sids"]
            first = min(borrow or [2210])
            labels = ["A;  B" if i in borrow else "test" for i in range(first, 2210)]
            labels.append("x" * {0: 3, 1: 9, 8: 2, 9: 2}[lang])
            offsets = [16]
            for label in labels:
                offsets.append(offsets[-1] + 2 * len(label))
            fmt = f"<{len(offsets)}I"
            index = struct.pack(fmt, *offsets)
            text = "".join(labels).encode("utf-16le")
            win = dict(spec, index=span(0, index), text=span(len(index), text))
            buf = bytearray(index + text)
            with patch.dict(strings, windows=[win]):
                z.apply_strings(buf)
            updated = struct.unpack_from(fmt, buf)
            self.assertEqual((updated[0], updated[-1]), (16, offsets[-1]))
            for sid, (a, b) in enumerate(zip(updated, updated[1:]), first):
                actual = buf[len(index) + a - 16:len(index) + b - 16].decode("utf-16le")
                expected = labels[sid - first]
                if sid in borrow:
                    expected = "A;   B" if lang == 1 else "A; B"
                if sid == 2210:
                    expected = "Furry" if lang else "ケモノ"
                self.assertEqual(actual, expected)

    def test_menus_keep_events_paired_and_grid_positions_fixed(self):
        buf = bytearray()

        def rows(n, stride):
            data = b"".join(bytes([i]) * stride for i in range(n))
            entry = span(len(buf), data)
            buf.extend(data)
            return entry

        main = dict(rows=rows(8, 44), events=rows(8, 8))
        strip = dict(enum_slot=rows(7, 8), icons=rows(7, 2), sids=rows(7, 4))
        grid = dict(rows=rows(7, 24))
        with patch.dict(z.LAYERS["ui_menus"], tables=[main]), \
                patch.dict(z.LAYERS["ui_imenu"], strips=[strip], grids=[grid]):
            z.apply_menus(buf)
        for entry, step in ((main["rows"], 44), (main["events"], 8)):
            self.assertEqual(list(buf[z._span(entry)][::step]), [0, 5, 1, 2, 3, 4, 6, 7])
        order = [0, 5, 1, 2, 3, 4, 6]
        for key, stride in (("enum_slot", 8), ("icons", 2), ("sids", 4)):
            self.assertEqual(list(buf[z._span(strip[key])][::stride]), order)
        self.assertEqual(list(buf[z._span(strip["enum_slot"])][4::8]), list(range(7)))
        self.assertEqual(list(buf[z._span(grid["rows"])][8::24]), order)
        self.assertEqual(list(buf[z._span(grid["rows"])][::24]), list(range(7)))


class StackTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plugin = self.root / "stack.zplugin"
        self.stock = bytes(0x20000)
        self.base = b"x" + self.stock[1:]

    def test_v6_materialization_and_wrong_firmware(self):
        stock = bytes(boot(0x20000))
        valid_base = bytearray(stock)
        valid_base[0x10000] = 0x5A
        anchors = {k: span(z._offset(s), stock[z._span(s)]) for k, s in z.PATCH_MANIFEST["boot_anchors"].items()}
        with patch.dict(z.PATCH_MANIFEST, boot_anchors=anchors):
            for fw in (z.FW_C311, z.FW_C311 - 1):
                args = dict(z.PACK_ARGS, fw_version=fw)
                z.mksappatch.build_verified(self.plugin, original=stock, patched=bytes(valid_base), **args)
                if fw == z.FW_C311:
                    base, info = z.load_base(stock, stack_zplugin=self.plugin)
                    self.assertEqual(base, bytes(valid_base))
                    self.assertEqual(info["stack_input_sha256"], sha256(self.plugin.read_bytes()).hexdigest())
                else:
                    with self.assertRaisesRegex(ValueError, "firmware version mismatch"):
                        z.load_base(stock, stack_zplugin=self.plugin)

    def test_base_trailer_and_anchors(self):
        stock = bytes(boot(0x20000))
        path = self.root / "base.eg"
        stack_plugin = self.root / "bad_stack.zplugin"
        anchors = {k: span(z._offset(s), stock[z._span(s)]) for k, s in z.PATCH_MANIFEST["boot_anchors"].items()}
        with patch.object(z, "EG_LEN", len(stock)), patch.dict(z.PATCH_MANIFEST, boot_anchors=anchors):
            path.write_bytes(stock + b"zz")
            base, info = z.load_base(stock, base_eg=path)
            self.assertEqual(base, stock)
            self.assertEqual(info["stack_input_sha256"], sha256(path.read_bytes()).hexdigest())
            for off in (0, 0x8008, 0x80E8, 0x8100, 0x8150):
                bad = bytearray(stock)
                bad[off] ^= 1
                path.write_bytes(bad)
                z.mksappatch.build_verified(stack_plugin, original=stock, patched=bytes(bad), **z.PACK_ARGS)
                with self.subTest(kind="base-eg", off=hex(off)), \
                        self.assertRaisesRegex(z.PatchConflictError, "MMU/BSS"):
                    z.load_base(stock, base_eg=path)
                with self.subTest(kind="stack-zplugin", off=hex(off)), \
                        self.assertRaisesRegex(z.PatchConflictError, "MMU/BSS"):
                    z.load_base(stock, stack_zplugin=stack_plugin)

            # Over-limit .bss (0x2091000) must be rejected identically on BOTH inputs,
            # even when AF hooks are disabled (z8-core / --no-af-hooks).
            over_bss = bytearray(stock)
            struct.pack_into("<Q", over_bss, 0x80E8, 0x2091000)
            path.write_bytes(over_bss)
            z.mksappatch.build_verified(stack_plugin, original=stock, patched=bytes(over_bss), **z.PACK_ARGS)
            for label, kwargs in (("base-eg", dict(base_eg=path)), ("stack-zplugin", dict(stack_zplugin=stack_plugin))):
                with self.subTest(over_bss=label), \
                        self.assertRaisesRegex(z.PatchConflictError, "boot stack limit"):
                    z.load_base(stock, **kwargs)
            out_path = self.root / "should_not_exist.zplugin"
            for extra in (("--profile", "z8-core"), ("--profile", "z8-full", "--no-af-hooks")):
                with self.subTest(cli_over_bss=extra), \
                        patch.object(z, "load_stock_eg", return_value=stock), \
                        patch("pcnnp_tools.assemble_release.assemble") as assemble, \
                        redirect_stdout(StringIO()):
                    with self.assertRaisesRegex(SystemExit, "PatchConflictError.*boot stack limit"):
                        cli.main(["build-z8-plugin", "--eg", "stock", "--stack-zplugin", str(stack_plugin),
                                  *extra, "--out", str(out_path)])
                    assemble.assert_not_called()
                    self.assertFalse(out_path.exists())

    def test_fail_fast_before_assembly(self):
        with patch.object(z, "load_stock_eg", return_value=self.stock), \
                patch.object(z, "load_base", return_value=(self.base, {})), \
                patch("pcnnp_tools.assemble_release.assemble") as assemble, redirect_stdout(StringIO()):
            with self.assertRaisesRegex(SystemExit, "PatchConflictError.*slot 754"):
                cli.main(["build-z8-plugin", "--eg", "stock", "--base-eg", "other", "--out", str(self.plugin)])
            assemble.assert_not_called()
            self.assertFalse(self.plugin.exists())

    def test_conflict_diagnostics(self):
        for name, entry, hint in (
            ("ui_imenu", z.LAYERS["ui_imenu"]["strips"][0]["icons"], "--no-ui"),
            ("stage2b1", z.BA2["slices"][0], "--no-ba2"),
            ("model_754", z.LAYERS["model_754"], "slot 754"),
        ):
            with self.assertRaises(z.PatchConflictError) as caught:
                z._guard(b"", name, entry)
            digest = entry.get("pre_sha256") or entry["stock_sha256"]
            for token in (hint, name, entry["va"], entry["eg_offset"], "NOR unit", digest, "actual"):
                self.assertIn(token, str(caught.exception))

    def test_overlap_even_if_restoring_stock_and_out_of_scope(self):
        with self.assertRaisesRegex(z.PatchConflictError, "overlap"):
            z._diff(self.base, self.stock, stock=self.stock, allowed=[(0, 1)])
        with self.assertRaisesRegex(ValueError, "Unauthorized"):
            z._diff(self.stock, self.base, stock=self.stock, allowed=[(1, 4)])

    def test_disjoint_composition_in_shared_unit(self):
        patched = bytearray(self.base)
        patched[1] = patched[-1] = 3
        meta = dict(stack_source="base-eg", stack_input_name="base.eg", stack_input_sha256=z._sha(self.base))
        with patch.object(z, "EG_LEN", len(self.stock)), \
                patch.object(z, "_targets", return_value=[("fake", span(1, self.stock[1:]))]), \
                cli.OutputBatch([]) as batch:
            result = z.audit_and_pack(self.stock, self.base, bytes(patched), self.plugin, batch,
                                      "z8-model-only", meta, ui=False, ba2=False)
            batch.publish()
        self.assertEqual(z.replay_zplugin(self.plugin, self.stock), patched)
        self.assertEqual(json.loads(self.plugin.with_suffix(".zplugin.json").read_bytes()), result)
        self.assertEqual(result["third_party_touched_phys_nor_units"], [22])
        self.assertEqual(result["furrykon_touched_phys_nor_units"], [22, 23])
        self.assertTrue(result["offline_replay_verified"])
        for key in ("offline_regression_verified", "matches_live_verified_golden_eg", "matches_live_verified_golden_plugin"):
            self.assertFalse(result[key])

    def test_argument_guards(self):
        for extra in ("--p0 x", "--eg x", "--stack-zplugin a --base-eg b", "--base-eg a --base-eg b",
                      "--stack-zplugin a --stack-zplugin b", "--profile z8-core --profile z8-core",
                      "--no-ui --no-ui", "--no-ba2 --no-ba2", "--no-af-hooks --no-af-hooks",
                      "--icons-dir a --icons-dir b", "--icons-dir=a --icons-dir=b",
                      "--out-dir a --out-dir b", "--out-dir=a --out-dir=b",
                      "--out a.zplugin --out b.zplugin", "--out=a.zplugin --out=b.zplugin"):
            with self.subTest(usage_error=extra), redirect_stderr(StringIO()), \
                    self.assertRaises(SystemExit) as caught:
                cli.main(["build-z8-plugin", "--eg", "stock", *extra.split()])
            self.assertEqual(caught.exception.code, 2)
        for extra in ("--profile z8-model-only --no-ui", "--profile z8-model-only --no-ba2",
                      "--profile z8-model-only --no-af-hooks", "--profile z8-core --no-af-hooks"):
            with self.subTest(option_conflict=extra), redirect_stderr(StringIO()), \
                    self.assertRaisesRegex(SystemExit, "already skips"):
                cli.main(["build-z8-plugin", "--eg", "stock", *extra.split()])


SITES = (0x40FF0104, 0x40FF340C, 0x4103C954, 0x410FA424, 0x410FB524,
         0x410FC5E0, 0x410FAEDC, 0x410FCC50, 0x410FD42C)
PAGES = (0x6C, 0x994, 0xA78, 0xB34, 0xC24, 0xEB0, 0xFB8, 0x1144)
FIXED = (0x401C8C00, 0x401CA000, 0x401CB000)
MOVED = (0x40196000, 0x40197000, 0x40198000)


def boot(size=0x100000):
    buf = bytearray(size)
    for key, addr in z.BSS["boot_fields"].items():
        struct.pack_into("<Q", buf, int(addr, 16) - z.BASE_VA, int(z.BSS[key], 16))
    struct.pack_into("<3Q", buf, 0x80E0, 0x2FB000, 0x208E000, 0xA02AFB000)
    struct.pack_into("<3Q", buf, 0x8098, 0x8000, 0x14DEFE4, 0x40168000)
    return buf


def decode(word, pc):
    if word >> 26 in (5, 37):
        value, bits = word, 26
    elif word >> 24 == 84 or (word >> 25) & 63 == 26:
        value, bits = word >> 5, 19
    elif (word >> 25) & 63 == 27:
        value, bits = word >> 5, 14
    else:
        return None
    sign = 1 << (bits - 1)
    return pc + 4 * ((value & (sign - 1)) - (value & sign))


class RelocationTests(unittest.TestCase):
    def test_manifest(self):
        self.assertEqual(tuple(int(h["va"], 16) for h in z.HOOKS), SITES)
        self.assertEqual(tuple(z._offset(h) + z.BASE_VA for h in z.HOOKS), SITES)
        self.assertEqual(z._sha(b"".join(bytes.fromhex(h["pre_sha256"]) for h in z.HOOKS)),
                         "26af8e076a84192d76edf557affb574c130e3dc92ca71bec7d5dd060073de18a")
        self.assertEqual([h["size"] for h in z.HOOKS], [4] * 9)
        roi_guards = z.LAYERS["stage2b2_roi"]["guards"]
        self.assertEqual([(g["va"], g["eg_offset"], g["size"]) for g in roi_guards],
                         [("0x4103c958", "0xedc958", 4)])
        self.assertEqual(roi_guards[0]["pre_sha256"],
                         "617ca36d79393b20be8fbee64686aa541cd02affb0054813dd3b9abc0ac9f687")
        self.assertEqual(tuple(int(s, 16) for s in z.BH["bss_mov_offsets"]), PAGES)
        self.assertEqual(z.PATCH_MANIFEST["modules"]["af_hooks"], list(z.AF_WORDS))
        self.assertEqual(len(set().union(*(v["units"] for v in z.LAYERS.values()))), 46)
        for name, va, size in zip(z.AF_WORDS, FIXED, (772, 484, 4512), strict=True):
            spec = z.LAYERS[name]["cave"]
            raw = z._pack_words(z.AF_WORDS[name])
            self.assertEqual((int(spec["preferred_va"], 16), spec["size"], len(raw)), (va, size, size))
            self.assertEqual(z._sha(raw), spec["sha256"])

    def test_guard_both_images_and_both_edges(self):
        for addr in (0x68C00, 0x36000):
            for delta in (-64, 0, 772 + 63):
                for image in ("stock", "base"):
                    with self.subTest(addr=addr, delta=delta, image=image):
                        stock, base = boot(), boot()
                        if addr == 0x36000:
                            base[0x68C00] = 1
                        (stock if image == "stock" else base)[addr + delta] = 7
                        va = z._find_caves(stock, base)["stage2a"]
                        self.assertTrue(va >= 0x40196000 and va % 256 == 0)
                        self.assertFalse(va - 64 <= z.BASE_VA + addr + delta < va + 772 + 64)
        with self.assertRaisesRegex(z.PatchConflictError, "--no-af-hooks"):
            z._find_caves(boot(), b"x" * 0x100000)

    def test_upward_only_and_exact_shared_transition(self):
        stock = boot()
        base = stock.copy()
        for old, page in ((0x208E000, 0xA04B89000), (0x208F000, 0xA04B8A000)):
            new = base.copy()
            alloc = z.allocate_bss_page(new)
            self.assertEqual(alloc["page_va"], hex(page))
            self.assertEqual(alloc["new_bss_len"], hex(old + 4096))
            self.assertEqual((alloc["root_pa"], alloc["pool_end"], alloc["stack_gap"]),
                             ("0xa04b8c000", "0xa04c50000", "0x1000"))
            shared = z._shared_bss_offsets(stock, base, new, alloc)
            self.assertEqual(shared, set() if base == stock else {0x80E9})
            for off in (0x80E0, 0x80E9, 0x80F7):
                new[off] ^= 1
                with self.assertRaises(z.PatchConflictError):
                    z._shared_bss_offsets(stock, base, new, alloc)
                new[off] ^= 1
            base = new
        with self.assertRaisesRegex(z.PatchConflictError, "-0x3000.*--no-af-hooks"):
            z.allocate_bss_page(base)
        self.assertEqual(struct.unpack_from("<Q", base, 0x80E8)[0], 0x2090000)
        for off in (0x80E0, 0x80E8, 0x80F0, 0x8008, 0x8100, 0x8118, 0x8150):
            bad = stock.copy()
            bad[off] ^= 1
            with self.assertRaises(z.PatchConflictError):
                z.allocate_bss_page(bad)

    def test_fixed_and_relocated_branches(self):
        for layout, page in ((FIXED, 0xA04B89000), (MOVED, 0xA04B8A000),
                             ((0x40196500, 0x401CA000, 0x40198900), 0xA04B89000)):
            buf = boot(0x1000000)
            struct.pack_into("<Q", buf, 0x80E8, page - 0xA02AFB000)
            loc = dict(zip(z.AF_WORDS, layout))
            meta = z.apply_af(buf, loc, z.allocate_bss_page(buf.copy()))
            self.verify_links(buf, layout, page)
            if layout == FIXED:
                hashes = [z.LAYERS[k]["cave"].get("linked_sha256", z.LAYERS[k]["cave"]["sha256"]) for k in loc]
            elif layout == MOVED:
                hashes = ["2b67f6537d879b1fa805ac593080de3b049e2e8b24089266d706236ac8b04376",
                          "2777aaf3e5652183242f45f9d1894e70a39b0981a67bcd91fc3caa4e27cf1a67",
                          "76a21f39d4839b24fb8f0f193820d82deb11f58bd8b53cd2f02a8003b53a9c26"]
            else:
                continue
            self.assertEqual([item["sha256"] for item in meta["relocated_caves"].values()], hashes)

    def verify_links(self, buf, layout, page):
        a, roi, bh = layout
        targets = (a + 0x2DC, a, roi, bh + 0x958, bh + 0xA0C, bh + 0xB00, bh + 0xB9C, bh + 0xE48, bh + 0x10DC)
        for pc, target in zip(SITES, targets, strict=True):
            word, = struct.unpack_from("<I", buf, pc - z.BASE_VA)
            self.assertEqual((word >> 26, decode(word, pc)), (37 if pc in SITES[1:3] else 5, target))
        for old, va, words in zip(FIXED, layout, z.AF_WORDS.values(), strict=True):
            actual = struct.unpack_from(f"<{len(words)}I", buf, va - z.BASE_VA)
            for i, (orig, new) in enumerate(zip(words, actual)):
                target = decode(orig, old + 4 * i)
                if target is None:
                    self.assertIsNone(decode(new, va + 4 * i))
                    continue
                op = orig >> 26
                if va == a and i == 5:
                    target, op = bh, 5
                elif va == bh and 4 * i == 0x954:
                    target = a + 24
                elif old <= target < old + len(words) * 4:
                    target += va - old
                self.assertEqual((new >> 26, decode(new, va + 4 * i)), (op, target))
        for off, reg, count, target in [(x, 17, 3, page) for x in PAGES] + [(0x94C, 30, 2, a + 24)]:
            run = struct.unpack_from(f"<{count}I", buf, bh + off - z.BASE_VA)
            self.assertEqual([word & ~0x1FFFE0 for word in run],
                             [op | reg for op in (0xD2800000, 0xF2A00000, 0xF2C00000)[:count]])
            self.assertEqual(sum(((w >> 5) & 65535) << (16 * i) for i, w in enumerate(run)), target)

    def test_all_hook_conflicts_before_assembly(self):
        stock = bytes(boot(0x1000000))
        base = bytearray(stock)
        hooks = [dict(h, pre_sha256=z._sha(bytes(4))) for h in z.HOOKS]
        roi_layer = dict(z.LAYERS["stage2b2_roi"],
                         guards=[dict(g, pre_sha256=z._sha(bytes(4))) for g in z.LAYERS["stage2b2_roi"]["guards"]])
        with patch.object(z, "HOOKS", hooks), patch.dict(z.LAYERS, stage2b2_roi=roi_layer), \
                patch.object(z, "load_stock_eg", return_value=stock), \
                patch.object(z, "load_base", return_value=(base, {})), patch.object(z, "guard_targets"), \
                patch("pcnnp_tools.assemble_release.assemble") as assemble:
            for item in (*hooks, *roi_layer["guards"]):
                base[z._offset(item)] = 1
                log = StringIO()
                with self.subTest(site=item["va"]), redirect_stdout(log), \
                        self.assertRaisesRegex(SystemExit, f"PatchConflictError.*{item['va']}.*--no-af-hooks"):
                    cli.main(["build-z8-plugin", "--eg", "stock", "--base-eg", "other"])
                self.assertIn("[0/2]", log.getvalue())
                self.assertNotIn("[1/2]", log.getvalue())
                base[z._offset(item)] = 0
            assemble.assert_not_called()

    def test_synthetic_stack_and_switches(self):
        # Small data fixtures, real code locations, relocation and v6 replay.
        with ExitStack() as ctx:
            root = Path(ctx.enter_context(TemporaryDirectory()))
            stock = boot(0x1000000)
            stock[0x36100] = 1
            stock[0x20000:0x20008] = struct.pack("<II", 0, 6)
            stock[0x20010:0x20016] = b"123456"
            model, rank = root / "model", root / "rank"
            model.write_bytes(b"model")
            rank.write_bytes(b"rank")
            curves = root / "curves"
            curves.write_text(json.dumps(dict(profiles=[
                dict(filename=z.rank_filename("z8-full", flag), expected_sha256=z._sha(b"rank"), gates=[])
                for flag in (False, True)])), encoding="utf8")
            anchors = {k: span(z._offset(s), stock[z._span(s)]) for k, s in z.PATCH_MANIFEST["boot_anchors"].items()}
            ctx.enter_context(patch.dict(z.PATCH_MANIFEST, boot_anchors=anchors))
            ctx.enter_context(patch.multiple(z, EG_LEN=len(stock), EG_STOCK_SHA256=z._sha(stock), CURVES=curves,
                                             HOOKS=[dict(h, pre_sha256=z._sha(bytes(4))) for h in z.HOOKS]))
            decoder = span(0x22000, bytes(4))
            ctx.enter_context(patch.dict(z.BA2, slices=[dict(decoder, pre_sha256=decoder["stock_sha256"])],
                                        decoder=decoder, decoder_post_sha256=z._sha(b"test")))
            ctx.enter_context(patch.object(z, "STAGE2B1_BA2_TOP32_SLICES",
                                           [(0, 4, decoder["stock_sha256"], b"test".hex())]))
            window = dict(lang=0, replacement="ケモノ", borrow_sids=[],
                          index=span(0x20000, stock[0x20000:0x20008]), text=span(0x20010, b"123456"))
            roi_layer = dict(z.LAYERS["stage2b2_roi"],
                             guards=[dict(g, pre_sha256=z._sha(bytes(4))) for g in z.LAYERS["stage2b2_roi"]["guards"]])
            ctx.enter_context(patch.dict(z.LAYERS, model_754=dict(span(0x21000, bytes(5)), units=[24],
                                                                  result_sha256=z._sha(b"model")),
                                        rank_table_754=dict(span(0x21100, bytes(4)), units=[24]),
                                        stage2b2_roi=roi_layer,
                                        ui_strings=dict(sid=2210, languages=[0], windows=[window],
                                                        tab_dir=window["index"], blob_dir=window["text"]),
                                        ui_icons=dict(icons=[]), ui_menus=dict(tables=[], order=[], units=[]),
                                        ui_imenu=dict(strips=[], grids=[], order=[], units=[])))
            base = stock.copy()
            base[0x68C00:0x70000] = b"\xaa" * 0x7400
            base[0x36100] = 0  # Third-party clear inside the fallback cave.
            struct.pack_into("<Q", base, 0x80E8, 0x208F000)
            # Also verify ROI return instruction guard (0x4103C958) blocks AF build but allows --no-af-hooks.
            bad_roi_ret = base.copy()
            bad_roi_ret[0xEDC958] ^= 1
            with self.assertRaisesRegex(z.PatchConflictError, "0x4103c958.*--no-af-hooks"):
                z.plan_af(stock, bad_roi_ret)
            out_roi_skip = root / "roi_ret_no_af.zplugin"
            with cli.OutputBatch([]) as batch:
                res_skip = z.build_zplugin(
                    stock=stock, base=bytes(bad_roi_ret),
                    provenance=dict(stack_source="base-eg", stack_input_name="bad_roi.eg",
                                    stack_input_sha256=z._sha(bad_roi_ret)),
                    model_path=model, rank_table_path=rank, out_path=out_roi_skip, batch=batch,
                    no_af_hooks=True,
                )
                batch.publish()
            self.assertEqual(res_skip["skipped_modules"], ["af_hooks"])
            self.assertEqual(z.replay_zplugin(out_roi_skip, stock)[0xEDC958], bad_roi_ret[0xEDC958])

            path = root / "base.eg"
            path.write_bytes(base)
            base, info = z.load_base(stock, base_eg=path)
            for skips in ((), ("ui",), ("ba2",), ("af_hooks",)):
                out = root / f"test{len(skips)}.zplugin"
                with self.subTest(skips=skips), cli.OutputBatch([]) as batch:
                    result = z.build_zplugin(stock=stock, base=base, provenance=info, model_path=model,
                                              rank_table_path=rank, out_path=out, batch=batch,
                                              **{"no_" + key: True for key in skips})
                    batch.publish()
                eg = z.replay_zplugin(out, stock)
                self.assertEqual(json.loads(out.with_suffix(".zplugin.json").read_bytes()), result)
                self.assertEqual(result["skipped_modules"], list(skips))
                self.assertEqual(result["third_party_touched_phys_nor_units"], [22, 25, 28])
                self.assertEqual(result["stack_input_sha256"], z._sha(base))
                self.assertEqual(result["stack_input_name"], path.name)
                self.assertEqual(result["stack_source"], "base-eg")
                self.assertEqual(result["changed_bytes"], z._diff(stock, eg)[0])
                self.assertEqual(eg[0x36100], 0)
                self.assertEqual(eg[0x68C00:0x70000], base[0x68C00:0x70000])
                self.assertEqual(eg[0x21000:0x21005], b"model")
                self.assertEqual(eg[0x21100:0x21104], b"rank")
                self.assertEqual(eg[0x22000:0x22004], bytes(4) if "ba2" in skips else b"test")
                self.assertEqual(eg[0x20010:0x20016], b"123456" if "ui" in skips else "ケモノ".encode("utf-16le"))
                if "af_hooks" in skips:
                    self.assertEqual(eg[0x8000:0x8160], base[0x8000:0x8160])
                    self.assertEqual(eg[0x36000:], base[0x36000:])
                    self.assertIsNone(result["bss_allocation"])
                else:
                    self.assertEqual(result["bss_allocation"]["new_bss_len"], "0x2090000")
                    layout = tuple(int(v["cave_va"], 16) for v in result["relocated_caves"].values())
                    self.assertEqual(layout, (0x40196200, *MOVED[1:]))
                    self.verify_links(eg, layout, 0xA04B8A000)
