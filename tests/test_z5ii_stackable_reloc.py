"""Synthetic Z5II composition, relocation and contract tests. No camera inputs."""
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
from furrykon_cli import z5ii_builder as b


def boot(size=0x100000, bss_len=0x2209000):
    buf = bytearray(size)
    for field, value in ((8, 0xA04EE5000), (0x98, 0x8000), (0xA0, size - 0x8000), (0xA8, 0x40168000),
                         (0xE0, 0x415000), (0xE8, bss_len), (0xF0, 0xA02C15000),
                         (0x100, 0x4000), (0x108, 0xA04E20000), (0x118, 0xC0000),
                         (0x120, 0xA04E24000), (0x150, 0xA02800000)):
        struct.pack_into("<Q", buf, 0x8000 + field, value)
    return buf


def signed(value, width):
    return value - (1 << width) if value >> (width - 1) else value


def decode(word, pc):
    if word >> 26 in (5, 37):
        return pc + signed(word % (1 << 26), 26) * 4
    if word >> 24 == 84 or (word >> 25) & 63 == 26:
        return pc + signed((word >> 5) % (1 << 19), 19) * 4
    if (word >> 25) & 63 == 27:
        return pc + signed((word >> 5) % (1 << 14), 14) * 4
    return None


def immediate(words, off, count):
    run = words[off // 4:off // 4 + count]
    return sum(((word >> 5) & 65535) << (16 * i) for i, word in enumerate(run))


CAVES = {
    "stage2a_patch2": (0x401C8C00, b.STAGE2A_PATCH2_WORDS),
    "stage2b2_roi": (0x401CA000, b.STAGE2B2_ROI_WORDS),
    "stage2c_bh02c": (0x401CB000, b.STAGE2C_BH02C_WORDS),
    "stage2d_bh02d": (0x401CB000, b.STAGE2D_BH02D_WORDS),
}
PAGES = (0x70, 0x264, 0x664, 0x7AC, 0x94C, 0xA64, 0xDE4, 0x1284, 0x16E8)


def verify_targets(case, eg, report):
    loc = {k: int(v["cave_va"], 16) for k, v in report["relocated_caves"].items()}
    parent = loc["stage2a_patch2"]
    bh = loc.get("stage2d_bh02d", loc.get("stage2c_bh02c"))
    page = int(report["bss_allocation"]["page_va"], 16)
    hooks = [(0x40FC7934, parent, 37), (0x4100FC58, loc["stage2b2_roi"], 37)]
    for addr, _, word in b.STAGE2C_BH02C_HOOKS:
        entry = decode(word, addr) - 0x401CB000
        site = parent + addr - 0x401C8C00 if addr < 0x40200000 else addr
        hooks.append((site, bh + entry, 5))
    for site, target, kind in hooks:
        insn = struct.unpack_from("<I", eg, site - b.BASE_VA)[0]
        case.assertEqual((insn >> 26, decode(insn, site)), (kind, target))
    branches = 0
    for name, va in loc.items():
        old, words = CAVES[name]
        case.assertGreaterEqual(va, 0x40196000)
        case.assertEqual(va % 256, 0)
        actual = struct.unpack_from(f"<{len(words)}I", eg, va - b.BASE_VA)
        if va == bh:
            case.assertEqual(immediate(actual, 0x5BC, 2), parent + 24)
            case.assertEqual([immediate(actual, off, 3) for off in PAGES], [page] * 9)
        for i, (orig, new) in enumerate(zip(words, actual)):
            if va == parent and i * 4 in (20, 724):
                continue  # The two nested B sites are checked above.
            target = decode(orig, old + i * 4)
            if target is None:
                case.assertIsNone(decode(new, va + i * 4))
                if va != bh or not (0x5BC <= 4 * i < 0x5C4 or any(x <= 4 * i < x + 12 for x in PAGES)):
                    case.assertEqual(orig, new)
                continue
            if old <= target < old + len(words) * 4:
                target += va - old
            elif target == 0x401C8C18:
                target = parent + 24
            case.assertEqual(new >> 26, orig >> 26)
            case.assertEqual(decode(new, va + i * 4), target, (name, hex(i * 4)))
            branches += 1
    return branches


class RelocationTests(unittest.TestCase):
    def test_golden_and_manifest(self):
        doc = json.loads((b.Z5II_DIR / "patch_manifest.json").read_bytes())
        self.assertEqual(doc["target"]["eg_sha256"], b.EG_STOCK_SHA256)
        self.assertEqual(int(doc["target"]["fw_version"], 16), b.FW_C120)
        self.assertEqual(doc["nor"]["unit_size"], b.NOR_UNIT)
        self.assertEqual(doc["nor"]["eg_bytes"], b.EG_LEN)
        self.assertEqual(int(doc["rx_text"]["scan_start"], 16), 0x40196000)
        self.assertEqual(int(doc["rx_text"]["verified_rx_start"], 16), 0x40196000)
        hooks = (b.STAGE2A_PATCH1_WORDS[0], b.STAGE2A_PATCH2_HOOK, b.STAGE2B2_ROI_HOOK,
                 *b.STAGE2C_BH02C_HOOKS[1:-1])
        self.assertEqual([(int(h["va"], 16), h["pre_sha256_prefix"]) for h in doc["external_hooks"]],
                         [(va, digest) for va, digest, _ in hooks])
        self.assertEqual([int(x, 16) for x in doc["bh"]["bss_mov_offsets"]], list(PAGES))
        layers = doc["layers"]
        self.assertEqual(layers["rank_table_754"]["stock_sha256"], b.RANK754_STOCK_SHA256)
        self.assertEqual(layers["model_754"]["size"], b.PCNNP754_LEN)
        self.assertEqual([(int(x["eg_offset"], 16), x["size"], x["pre_sha256"])
                          for x in layers["stage2b1_ba2_top32"]["slices"]],
                         [(p - b.NOR_EG_BASE, n, h) for p, n, h, _ in b.STAGE2B1_BA2_TOP32_SLICES])
        self.assertEqual(len(set().union(*(v["units"] for v in layers.values()))), 45)
        for name, (va, words) in CAVES.items():
            desc = layers[name]["cave"]
            self.assertEqual((int(desc["preferred_va"], 16), desc["size"]), (va, 4 * len(words)))
            self.assertEqual(desc["sha256"], sha256(struct.pack(f"<{len(words)}I", *words)).hexdigest())
            opt = dict(new_s2a_va=0x401C8C00, new_bss_page_va=0xA04E1E000) if va == 0x401CB000 else {}
            self.assertEqual(b.relocate_cave_words(words, va, va, **opt), words)

    def test_unsupported_targets_and_address_pair(self):
        for w in (0x54000040, 0x34000040, 0x35000040, 0x36000040, 0x37000040, 0x10000040, 0x58000040):
            with self.subTest(w=hex(w)), self.assertRaisesRegex(RuntimeError, "external"):
                b.relocate_cave_words((w,), 0x1000, 0x2000)
        for target in (-0x8000004, 0x8000000, 1):
            with self.assertRaises(RuntimeError):
                b.encode_branch(0, target)
        # Page-relative self pointer crosses a page during relocation.
        self.assertEqual(b.relocate_cave_words((0x90000000, 0x91040000), 0x1100, 0x2FFC),
                         (0x90000000, 0x913FF000))
        with self.assertRaisesRegex(RuntimeError, "ADRP"):
            b.relocate_cave_words((0x90000000, 0), 0x1000, 0x2000)
        for off in (*PAGES, 0x5BC, 0x5C4):
            words = list(b.STAGE2D_BH02D_WORDS)
            words[off // 4] ^= 32
            with self.assertRaisesRegex(RuntimeError, "references mismatch"):
                b.relocate_cave_words(words, 0x401CB000, 0x40197000, new_s2a_va=0x40196000,
                                      new_bss_page_va=0xA02C14000)

    def test_rx_and_guard_padding(self):
        buf = boot()
        buf[0x36000 - 64] = 5
        got = b.find_code_cave(buf, 512, 0x40195500, [(0x40196100, 0x40196400)], [0x41000000], stock_eg=bytes(buf))
        self.assertEqual(got, 0x40196500)
        with self.assertRaises(b.PatchConflictError):
            b.find_code_cave(buf, 512, got, [], [0], stock_eg=bytes(buf))
        for off, value in ((0x8098, 0), (0x80A0, 0x2000000), (0x80A8, 0x40169000)):
            bad = buf.copy()
            struct.pack_into("<Q", bad, off, value)
            with self.assertRaisesRegex(b.PatchConflictError, "RX"):
                b.find_code_cave(bad, 512, got, [], [], stock_eg=bytes(buf))

    def test_preferred_and_scanned_caves_share_both_zero_guards(self):
        preferred, size = 0x401C8C00, 732
        off = preferred - b.BASE_VA
        self.assertEqual(b.RX_TEXT["guard"], 64)
        for image in ("stock", "base"):
            for delta in (-65, -64, -1, 0, size - 1, size, size + 63, size + 64):
                with self.subTest(image=image, delta=delta):
                    stock, base = boot(), boot()
                    target = stock if image == "stock" else base
                    target[off + delta] = 1
                    target[0x36000 + delta] = 1
                    got = b.find_code_cave(base, size, preferred, [], [], stock_eg=bytes(stock))
                    if -64 <= delta < size + 64:
                        self.assertNotIn(got, (preferred, 0x40196000))
                        at = got - b.BASE_VA
                        self.assertFalse(any(target[at - 64:at + size + 64]))
                    else:
                        self.assertEqual(got, preferred)
        for gap in (63, 64):
            reserved = [(preferred - 256, preferred - gap)]
            got = b.find_code_cave(boot(), size, preferred, reserved, [], stock_eg=bytes(boot()))
            self.assertEqual(got == preferred, gap == 64)

    def test_boot_stack_fence(self):
        for field in (8, 0xE0, 0xF0, 0x100, 0x108, 0x118, 0x120, 0x150):
            buf = boot()
            buf[0x8000 + field] ^= 1
            with self.assertRaises(b.PatchConflictError):
                b.allocate_bss_page(buf, True)
        with self.assertRaisesRegex(b.PatchConflictError, "low page also unavailable"):
            b.allocate_bss_page(boot(bss_len=0x220B000), True)
        with redirect_stderr(StringIO()) as err:
            alloc = b.allocate_bss_page(boot(bss_len=0x220A000), True)
        self.assertEqual(alloc["bss_allocation_mode"], "low_page_experimental")
        self.assertIn("Experimental low .bss page 0xA02C14000", err.getvalue())


class StackTests(unittest.TestCase):
    def setUp(self):
        self.stack = stack = ExitStack()
        self.addCleanup(stack.close)
        self.dir = Path(stack.enter_context(TemporaryDirectory()))
        self.out = self.dir / "result.zplugin"

    def synthetic(self):
        # Simulate only the code window. Replace stock fingerprints, never the relocation or packer.
        data = boot(0x1000000)
        data[0x100] = 8
        zero = sha256(bytes(4)).hexdigest()[:16]

        def empty(site):
            return site[0], zero, site[2]

        self.stack.enter_context(patch.multiple(
            b, EG_LEN=len(data), HOST_EYE_EXTENT_EG_OFF=0x100,
            EG_STOCK_SHA256=sha256(data).hexdigest(), STOCK_UNIT_SHA256={},
            STAGE2A_PATCH1_WORDS=tuple(map(empty, b.STAGE2A_PATCH1_WORDS)),
            STAGE2A_PATCH1_TAIL_GUARD=(b.STAGE2A_PATCH1_TAIL_GUARD[0], zero),
            STAGE2A_PATCH2_HOOK=empty(b.STAGE2A_PATCH2_HOOK),
            STAGE2B2_ROI_HOOK=empty(b.STAGE2B2_ROI_HOOK),
            STAGE2C_BH02C_HOOKS=tuple(empty(h) if h[0] >= 0x41000000 else h for h in b.STAGE2C_BH02C_HOOKS)))
        for attr in ("ui_targets", "apply_strings", "apply_icons", "apply_menu_reorder", "apply_imenu_reorder"):
            self.stack.enter_context(patch.object(b, attr, return_value=[]))
        self.stock = self.dir / "stock"
        self.stock.write_bytes(data)
        self.base = self.dir / "base"
        self.args = dict(eg_path=self.stock, mode="ui", out_path=self.out, stage2a=True,
                         stage2b_roi=True, stage2d_bh02d=True)
        return data

    def test_stack_parity_and_revert(self):
        data = self.synthetic()
        data[0x1234] ^= 1
        self.base.write_bytes(data + b"++")
        stock = self.stock.read_bytes()
        third = self.dir / "other.zplugin"
        b.mksappatch.build_verified(third, "z5ii", "nor-eg", bytes(32), stock, bytes(data), fw_version=b.FW_C120)
        summary = b.build_zplugin(**self.args, stack_zplugin=third)
        self.assertTrue(summary["stacked"])
        self.assertFalse(summary["matches_live_verified_golden_plugin"])
        self.assertEqual(summary["stack_input_name"], third.name)
        self.assertEqual(summary["stack_input_sha256"], sha256(third.read_bytes()).hexdigest())
        self.assertEqual(summary["third_party_touched_phys_nor_units"], [22])
        self.assertIn(28, summary["furrykon_touched_phys_nor_units"])
        self.assertEqual(summary["third_party_changed_bytes"], 1)
        self.assertEqual(summary["changed_bytes"], summary["furrykon_changed_bytes"] + 1)
        composed = b.replay_zplugin(self.out, stock)
        self.assertEqual(composed[0x1234], data[0x1234])
        base_summary = b.build_zplugin(**self.args, base_eg=self.base)
        self.assertEqual(base_summary["plugin_sha256"], summary["plugin_sha256"])
        self.assertEqual(base_summary["stack_input_name"], self.base.name)
        self.assertEqual(base_summary["stack_input_sha256"], sha256(self.base.read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, "original installed"):
            b.replay_zplugin(self.out, bytes(data))

    def test_zeroed_stock_regions_preserved_by_both_stack_inputs(self):
        data = self.synthetic()
        # Both the preferred site and the first aligned fallback were cleared by a third party.
        for off in (0x68C00, 0x36000):
            data[off - 64:off + 88] = bytes([1]) * 152
        stock = bytes(data)
        self.stock.write_bytes(stock)
        self.stack.enter_context(patch.object(b, "EG_STOCK_SHA256", sha256(stock).hexdigest()))
        for off in (0x68C00, 0x36000):
            data[off - 64:off + 88] = bytes(152)
        self.base.write_bytes(data)
        third = self.dir / "zeroed.zplugin"
        b.mksappatch.build_verified(third, "z5ii", "nor-eg", bytes(32), stock, bytes(data), fw_version=b.FW_C120)
        digests = set()
        for source in (dict(base_eg=self.base), dict(stack_zplugin=third)):
            with self.subTest(source=source):
                info = b.build_zplugin(**self.args, **source)
                self.assertEqual(info["third_party_changed_bytes"], 304)
                self.assertEqual(info["relocated_caves"]["stage2a_patch2"]["cave_va"], "0x40196100")
                eg = b.replay_zplugin(self.out, stock)
                for start, end in b.mksappatch.changed_runs(stock, data):
                    self.assertEqual(eg[start:end], data[start:end])
                digests.add(info["plugin_sha256"])
        self.assertEqual(len(digests), 1)

    def test_audit_rejects_overlap_even_if_allowed_or_restoring_stock(self):
        stock = bytes(16)
        with patch.multiple(b, EG_LEN=len(stock), EG_MIN_DATA_OFF=8):
            for off in (3, 13):
                base = bytearray(stock)
                base[off] = 1
                for value in (0, 2):
                    patched = base.copy()
                    patched[off] = value
                    with self.subTest(off=off, value=value), b.OutputBatch([]) as batch:
                        with self.assertRaisesRegex(b.PatchConflictError, f"write overlap.*EG[+]{off:#x}"):
                            b.audit_and_pack(stock, bytes(patched), self.out, {}, batch, None, {off},
                                             base_eg=bytes(base))
                        self.assertFalse(batch.files)
        self.assertFalse(list(self.dir.iterdir()))

    def test_descriptor_exception_requires_verified_allocation(self):
        stock = bytes(boot())
        base = bytes(boot(bss_len=0x220A000))
        result = bytearray(base)
        allocation = b.allocate_bss_page(result, True)
        allowed = set(range(0x80E0, 0x80F8))
        with patch.object(b, "EG_LEN", len(stock)), b.OutputBatch([]) as batch:
            with self.assertRaisesRegex(b.PatchConflictError, "write overlap"):
                b.audit_and_pack(stock, bytes(result), self.out, {}, batch, None, allowed, base_eg=base)
            result[0x80E9] ^= 1
            with self.assertRaisesRegex(b.PatchConflictError, "Unverified shared"):
                b.audit_and_pack(stock, bytes(result), self.out, {"bss_allocation": allocation},
                                 batch, None, allowed, base_eg=base)
            self.assertFalse(batch.files)

    def test_occupied_caves_and_bss(self):
        data = self.synthetic()
        data[0x60000:0x70000] = bytes([1]) * 65536
        struct.pack_into("<Q", data, 0x80E8, 0x220A000)
        self.base.write_bytes(data)
        with self.assertRaisesRegex(b.PatchConflictError, "0xa04ee8000 > stack0_va=0xa04ee5000.*0x3000"):
            b.build_zplugin(**self.args, base_eg=self.base)
        self.assertEqual(set(self.dir.iterdir()), {self.base, self.stock})
        for low in (True, False):
            if not low:
                struct.pack_into("<Q", data, 0x80E8, 0x2209000)
                self.base.write_bytes(data)
                self.args.update(stage2d_bh02d=False, stage2c_bh02c=True)
            with redirect_stderr(StringIO()) as err:
                info = b.build_zplugin(**self.args, base_eg=self.base, allow_low_bss_page=low)
            if low:
                self.assertIn("Experimental low .bss page 0xA02C14000", err.getvalue())
            eg = b.replay_zplugin(self.out, self.stock.read_bytes())
            self.assertEqual(eg[0x60000:0x70000], data[0x60000:0x70000])
            self.assertGreater(verify_targets(self, eg, info), 100)
            self.assertEqual(info["bss_allocation"]["page_va"], "0xa02c14000" if low else "0xa04e1e000")
            self.assertEqual(struct.unpack_from("<3Q", eg, 0x80E0),
                             (0x414000, 0x220B000, 0xA02C14000) if low else (0x415000, 0x220A000, 0xA02C15000))

    def test_all_hook_and_guard_conflicts(self):
        data = self.synthetic()
        sites = [(h[0], "stage2a_patch1") for h in (*b.STAGE2A_PATCH1_WORDS, b.STAGE2A_PATCH1_TAIL_GUARD)]
        sites.extend([(b.BASE_VA + 0x100, "stage2a_patch1"), (0x40FC7934, "stage2a_patch2"),
                      (0x4100FC58, "stage2b2_roi")])
        sites.extend((h[0], "stage2d_bh02d") for h in b.STAGE2C_BH02C_HOOKS[1:-1])
        for va, layer in sites:
            off = va - b.BASE_VA
            data[off] ^= 1
            self.base.write_bytes(data)
            msg = rf"{layer}.*{va:#x}.*{off:#x}.*NOR unit.*expected pre-hash.*actual pre-hash"
            with self.subTest(va=hex(va)), self.assertRaisesRegex(b.PatchConflictError, msg):
                b.build_zplugin(**self.args, base_eg=self.base)
            self.assertEqual(set(self.dir.iterdir()), {self.base, self.stock})
            data[off] ^= 1
        # Third-party Unit 239 OSD edit at legacy 0x40EFBD44 must NOT falsely conflict with BH-02d.
        osd_off = 0x40EFBD44 - b.BASE_VA
        data[osd_off] ^= 0x5A
        self.base.write_bytes(data)
        summary = b.build_zplugin(**self.args, base_eg=self.base)
        self.assertEqual(b.replay_zplugin(self.out, self.stock.read_bytes())[osd_off], data[osd_off])
        self.assertTrue(summary["offline_replay_verified"])

    def test_base_eg_rejects_corrupted_boot_anchors(self):
        data = self.synthetic()
        for off, pattern in ((0x0, "boot entry header"), (0x8008, "stack0_va"),
                             (0x80A0, "RX .text"), (0x8108, "page-table"), (0x8150, "ram_base")):
            bad = bytearray(data)
            bad[off] ^= 1
            self.base.write_bytes(bad)
            with self.subTest(off=hex(off)), self.assertRaisesRegex(b.PatchConflictError, pattern):
                b.build_zplugin(**self.args, no_af_hooks=True, base_eg=self.base)

    def test_data_slots_and_skips(self):
        stock = bytes(b.EG_LEN)
        base = bytearray(stock)
        flags = dict(ui=False, model=True, rank=True, **b.release_stages("z5ii-full"))
        targets = [(b.PCNNP754_EG_OFF + 33, "model_754"), (b.RANK754_EG_OFF + 2, "rank_table_754"),
                   (0x1DE3576, "stage2b1_ba2_top32")]
        targets.extend((x - b.NOR_EG_BASE, "stage2b1_ba2_top32") for x, *_ in b.STAGE2B1_BA2_TOP32_SLICES)
        for off, layer in targets:
            base[off] = 1
            with self.subTest(off=off), self.assertRaisesRegex(b.PatchConflictError, f"{layer}.*{off:#x}"):
                b.guard_targets(stock, base, **flags)
            base[off] = 0
        base[0x1DE3576] = base[0x40FC7934 - b.BASE_VA] = 1
        b.guard_targets(stock, base, ui=False, model=True, rank=True, **b.release_stages("z5ii-model-only"))

    def test_ui_directory_and_payload_guards(self):
        buf = bytearray(b.EG_LEN)
        for lang in b.STR_EXPECT:
            struct.pack_into("<Q", buf, b.STR_TAB_DIR + 8 * lang, b.BASE_VA + 0x10000)
            struct.pack_into("<Q", buf, b.STR_BLOB_DIR + 8 * lang, b.BASE_VA + 0x20000)
        for i in range(51):
            struct.pack_into("<I", buf, 0x10000 + 4 * (2046 + i), i * 4)
        for iid, *_ in b.ICON_SPECS:
            struct.pack_into("<Q", buf, b.ICON_TAB + 24 * iid + 16, b.BASE_VA + iid * 64)
        stock = bytes(buf)
        for layer, off, size in b.ui_targets(stock):
            at = off + size - 1
            buf[at] ^= 1
            with self.subTest(at=at), self.assertRaisesRegex(b.PatchConflictError, f"{layer}.*{at:#x}"):
                b.guard_targets(stock, buf, ui=True, model=False, rank=False, **b.release_stages("z5ii-model-only"))
            buf[at] ^= 1

    def test_invalid_plugin(self):
        m = b.mksappatch
        stock, new = bytes(64), b"a\0b" + bytes(61)
        m.build_verified(self.out, "z5ii", "nor-eg", bytes(32), stock, new, fw_version=b.FW_C120)
        data = self.out.read_bytes()
        for i, value in ((0, b"wrong"), (1, 5), (6, 55), (7, 0), (9, b"Other"), (10, b"Z8"),
                         (16, bytes(32)), (17, bytes(32)), (18, bytes(32))):
            fields = list(m.HEADER.unpack_from(data))
            fields[i] = value
            self.out.write_bytes(m.HEADER.pack(*fields) + data[m.HEADER.size:])
            with self.subTest(field=i), self.assertRaises(ValueError):
                b.replay_zplugin(self.out, stock)
        for index, value, msg in ((2, 0, "overlapping"), (2, 1, "maximal"), (4, 0, "CRC32"), (5, 0, "CRC32")):
            fields = list(m.HEADER.unpack_from(data))
            body = bytearray(data[m.HEADER.size:])
            row = list(m.RECORD.unpack_from(body, m.RECORD.size))
            row[index] = value
            m.RECORD.pack_into(body, m.RECORD.size, *row)
            fields[-1] = sha256(body).digest()
            self.out.write_bytes(m.HEADER.pack(*fields) + body)
            with self.assertRaisesRegex(ValueError, msg):
                b.replay_zplugin(self.out, stock)

    def test_duplicate_input_flags_exit_two_before_io(self):
        for main, prefix in ((cli.main, ["cli", "build-z5ii"]), (b.main, ["builder"])):
            for flag in ("--p0", "--eg", "--base-eg", "--stack-zplugin"):
                stock = [] if flag in ("--p0", "--eg") else ["--eg", "stock"]
                for second in ("one", "two"):
                    argv = [*prefix, *stock, "--out", "result.zplugin", flag, "one", f"{flag}={second}"]
                    with (self.subTest(argv=argv), patch.object(sys, "argv", argv),
                          redirect_stderr(StringIO()) as err, self.assertRaises(SystemExit) as exc):
                        main()
                    self.assertEqual(exc.exception.code, 2)
                    self.assertIn(f"{flag} may only be specified once", err.getvalue())

    def test_cli_switches(self):
        for main, prefix in ((cli.main, ["cli", "build-z5ii"]), (b.main, ["builder"])):
            for extra in (["--base-eg", "base", "--stack-zplugin", "plugin"],
                          ["--no-af-hooks", "--allow-low-bss-page"],
                          *[["--profile", "z5ii-model-only", flag] for flag in ("--no-ui", "--no-af-hooks", "--no-ba2")]):
                argv = [*prefix, "--eg", "stock", "--out", "result.zplugin", *extra]
                with patch.object(sys, "argv", argv), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                    main()
                self.assertEqual(exc.exception.code, 2)
        argv = ["cli", "build-z5ii", "--eg", "stock", "--no-ba2", "--no-ui", "--no-af-hooks"]
        with (patch.object(sys, "argv", argv), redirect_stdout(StringIO()), patch.object(cli, "OutputBatch") as batch,
              patch("pcnnp_tools.assemble_release.assemble"), patch.object(b, "load_stock_eg_file"),
              patch.object(b, "build_zplugin", return_value={}) as build):
            batch.return_value.__enter__.return_value.files.__getitem__.side_effect = lambda path: path
            cli.main()
            args = build.call_args.kwargs
            self.assertTrue(args["no_ba2"] and args["no_af_hooks"] and args["no_ui"])
            self.assertEqual(args["rank_table_path"].name, "rank_table_754_v3_3c.bin")

    def test_conflict_hints_fail_fast_and_cli_summary(self):
        # 1) Conflict hints per module
        stock = bytes(b.EG_LEN)
        for off, flag in ((b.PCNNP754_EG_OFF + 4, "slot 754 is occupied"),
                          (0x1DE3576, "--no-ba2"),
                          (0x40FC7934 - b.BASE_VA, "--no-af-hooks")):
            base = bytearray(stock)
            base[off] = 1
            with self.subTest(flag=flag), self.assertRaisesRegex(b.PatchConflictError, flag):
                b.guard_targets(stock, base, ui=False, model=True, rank=True, **b.release_stages("z5ii-full"))
        # 2) v5 header format hint
        bad_v5 = self.dir / "v5.zplugin"
        bad_v5.write_bytes(b"SAPLUGIN" + struct.pack("<I", 5) + bytes(64))
        with self.assertRaisesRegex(ValueError, "SAPLUGIN v6 nor-eg"):
            b.replay_zplugin(bad_v5, bytes(64))
        # 3) CLI fail-fast before staging model + PatchConflictError tag
        data = self.synthetic()
        data[0x40FC4544 - b.BASE_VA] ^= 1
        self.base.write_bytes(data)
        argv = ["cli", "build-z5ii", "--eg", str(self.stock), "--base-eg", str(self.base), "--out-dir", str(self.dir / "o")]
        with (patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as out,
              patch("pcnnp_tools.assemble_release.assemble") as mock_assemble,
              self.assertRaises(SystemExit) as exc):
            cli.main()
        mock_assemble.assert_not_called()
        self.assertNotIn("[1/2]", out.getvalue())
        self.assertIn("REFUSED: PatchConflictError:", str(exc.exception))
        self.assertIn("--no-af-hooks", str(exc.exception))
        # 4) No double REFUSED: prefix when loader raises REFUSED:
        argv2 = ["cli", "build-z5ii", "--eg", str(self.base), "--out-dir", str(self.dir / "o2")]
        with patch.object(sys, "argv", argv2), redirect_stdout(StringIO()), self.assertRaises(SystemExit) as exc2:
            cli.main()
        self.assertTrue(str(exc2.exception).startswith("REFUSED: "))
        self.assertFalse(str(exc2.exception).startswith("REFUSED: REFUSED:"))
        # 5) Terminal summary includes non-golden & --no-ui note
        fake_summary = {
            "plugin_sha256": "a" * 64,
            "plugin_bytes": 1234,
            "matches_live_verified_golden_plugin": False,
            "stacked": True,
            "stack_source": "stack-zplugin",
            "stack_input_name": "other.zplugin",
            "third_party_touched_phys_nor_units": [28, 774],
            "furrykon_touched_phys_nor_units": [22, 25],
            "touched_unit_count": 4,
            "skipped_modules": ["ui"],
            "relocated_caves": {"stage2a_patch2": {"preferred_va": "0x401c8c00", "cave_va": "0x40196000"}},
            "bss_allocation": {"bss_allocation_mode": "upward", "page_va": "0xa04e1e000"},
        }
        argv3 = ["cli", "build-z5ii", "--eg", "stock", "--no-ui"]
        with (patch.object(sys, "argv", argv3), redirect_stdout(StringIO()) as out3,
              patch.object(cli, "OutputBatch") as batch, patch("pcnnp_tools.assemble_release.assemble"),
              patch.object(b, "load_stock_eg_file"), patch.object(b, "build_zplugin", return_value=fake_summary)):
            batch.return_value.__enter__.return_value.files.__getitem__.side_effect = lambda path: path
            cli.main()
        text = out3.getvalue()
        self.assertIn("NON-GOLDEN (offline-verified only)", text)
        self.assertIn("0x401c8c00->0x40196000", text)
        self.assertIn("UI Note:", text)
