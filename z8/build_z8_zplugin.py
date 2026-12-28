#!/usr/bin/env python3
"""Offline Z8 C 3.11 composition. Stackable AF, model, decoder and UI layers."""
from __future__ import annotations

import argparse
import hashlib
import json
from itertools import chain
from pathlib import Path
import struct
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "z5ii"))
from build_z5ii_zplugin import (DEFAULT_ICONS_DIR, PatchConflictError, StoreOnce,
                                STAGE2B1_BA2_TOP32_SLICES, parse_png_meta)
from pcnnp_tools.outputs import OutputBatch
from relocation import branch_target, encode_branch, relocate_cave_words, rewrite_movz_movk
import mksappatch

MANIFEST_PATH = Path(__file__).with_name("patch_manifest.json")
PATCH_MANIFEST = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
LAYERS = PATCH_MANIFEST["layers"]
BA2 = LAYERS["stage2b1_ba2_top32"]
NOR = PATCH_MANIFEST["nor"]
NOR_UNIT = NOR["unit_size"]
NOR_EG_BASE = int(NOR["eg_base"], 16)
EG_LEN = NOR["eg_bytes"]
EG_STOCK_SHA256 = PATCH_MANIFEST["target"]["eg_sha256"]
FW_C311 = int(PATCH_MANIFEST["target"]["fw_version"], 16)
PACK_ARGS = dict(model="z8", region="nor-eg", vendor_pkg=bytes(32), fw_version=FW_C311, vendor="Nikon")
CURVES = REPO_ROOT / "model/weights/furrykon_754_v3_3c_designB_curves.json"


class StoreTrueOnce(argparse.Action):
    def __init__(self, option_strings, dest, default=False, help=None):
        super().__init__(option_strings, dest, nargs=0, default=default, help=help)

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, False):
            parser.error(f"{option_string} may only be specified once")
        setattr(namespace, self.dest, True)

# Original Z8 AArch64 streams, before cross-cave linking.
STAGE2A_PATCH2_WORDS = (
    0xB940DB08, 0x51001908, 0x34000048, 0x1438E30D, 0xA9BF7BF3, 0x9438E30B, 0xB947D2C3, 0x51000868,
    0x7101891F, 0x54001588, 0x52800284, 0x9B045863, 0x2A1F03E5, 0x2A1F03F3, 0x2A1F03E6, 0x52800027,
    0xAA1603EE, 0x294025C8, 0x7100691F, 0x54001442, 0x7100693F, 0x54001402, 0x2941ADCA, 0x7100315F,
    0x540013A1, 0x7100057F, 0x54001361, 0x1AC820E8, 0x1AC920E9, 0x0A0800CA, 0x2A0A00A5, 0x2A0800C6,
    0x2A090273, 0x910051CE, 0xEB0301DF, 0x54FFFDC3, 0xA9400B00, 0x8B150041, 0x8B140042, 0x52805C04,
    0x2A1F03E6, 0x36001133, 0x9B0408C8, 0xB942C909, 0x7100093F, 0x540010A1, 0xB942AD09, 0xB942B10A,
    0x7100215F, 0x54001021, 0x37F81009, 0x52800A0A, 0x7100693F, 0x540000C2, 0x9B0A012B, 0xB940316C,
    0x6B09019F, 0x54000F21, 0x1400000A, 0xAA0003EB, 0x5280034C, 0xB940316D, 0x6B0901BF, 0x540000A0,
    0x9101416B, 0x7100058C, 0x54FFFF61, 0x1400006F, 0x3940A16C, 0x6B06019F, 0x54000D81, 0x3940B167,
    0x710068FF, 0x54000D22, 0x9B0404E7, 0xB942ACEA, 0xB942B0EB, 0x6B09015F, 0x54000C81, 0x7100317F,
    0x54000C41, 0xB942C8EA, 0x7100095F, 0x54000BE1, 0xB942990A, 0x7100095F, 0x54000B88, 0x54000080,
    0x350000AA, 0x79C46108, 0x14000004, 0x79C4C908, 0x14000002, 0x79C1A908, 0x7100011F, 0x54000A6D,
    0xB942A0E9, 0x7100093F, 0x54000A08, 0x54000080, 0x350000A9, 0x9108D0EB, 0x14000004, 0x910980EB,
    0x14000002, 0x910340EB, 0x79C00169, 0x79C0056A, 0x9280000C, 0x9280000D, 0xAA1603EE, 0x294041CF,
    0x9B0405F1, 0x6B06021F, 0x54000080, 0xEB07023F, 0x540007C0, 0x14000027, 0x1ACF24B0, 0x37000770,
    0xEB07023F, 0x54000460, 0xB942AE2F, 0xB942B230, 0x310005FF, 0x540006A1, 0x7100321F, 0x54000661,
    0xB942CA2F, 0x710009FF, 0x54000601, 0x7941B62F, 0x710005FF, 0x540005A1, 0xB9429A2F, 0x710005FF,
    0x54000541, 0xB942A22F, 0x710005FF, 0x540004E1, 0xB942B62F, 0x110005EF, 0x710021FF, 0x54000468,
    0x79C1A22F, 0x79C1A630, 0x4B0901EF, 0x4B0A0210, 0x9B2F7DEF, 0x9B303E0F, 0xEB0C01FF, 0x9A8C21F0,
    0x9A8B31CB, 0x9A8C31EC, 0xEB0D021F, 0x9A8D320D, 0x910051CE, 0xEB0301DF, 0x54FFFA23, 0xB10005BF,
    0x54000240, 0x8B0C0D8F, 0xEB0D09FF, 0x540001E2, 0x8B080908, 0x9B087D08, 0xEB0C191F, 0x54000163,
    0xAA1603EE, 0xB94005CF, 0x6B0601FF, 0x54000081, 0xEB0B01DF, 0x54000040, 0xB90011DF, 0x910051CE,
    0xEB0301DF, 0x54FFFF03, 0x110004C6, 0x53017E73, 0x35FFEEB3, 0xA8C17BF3, 0xD65F03C0, 0x1A890145,
    0xA9BF2BE9, 0xD53B4209, 0x71000B7F, 0xFA4C0B80, 0x5280004A, 0x1A850145, 0xD51B4209, 0xA8C12BE9,
    0x14389C82,
)

STAGE2B2_ROI_WORDS = (
    0xD53B4209, 0xB96C96C8, 0x7100191F, 0x54000E41, 0xB94146C8, 0x7100191F, 0x54000DE1, 0xB9400808,
    0x7100191F, 0x54000D81, 0xB9403808, 0x7100051F, 0x54000D21, 0xB9400008, 0x51000D08, 0x71000D1F,
    0x54000089, 0x51002108, 0x7100091F, 0x54000C48, 0x79406408, 0x7106011F, 0x54000BE1, 0x79406808,
    0x7104011F, 0x54000B81, 0x79403008, 0x7103011F, 0x54000B22, 0x79403408, 0x7102011F, 0x54000AC2,
    0x39409408, 0x34000A88, 0xB9402808, 0x34000A48, 0xA9B553F3, 0xA9017BF5, 0xAA0003F3, 0xAA0103F4,
    0xD29C4015, 0xF2A08F95, 0xF2C00155, 0xA9422EAA, 0xA9022FEA, 0x943BAB86, 0x340007E0, 0xB94012A8,
    0x340007A8, 0x7940C2A8, 0x7940D2A9, 0x0B09052A, 0x4B08054A, 0x1100814A, 0x7101015F, 0x540006C8,
    0xB9402A6B, 0xB9402E6A, 0x1ACB094A, 0x7102CD7F, 0x54000168, 0x71018D7F, 0x52800CA8, 0x528008EC,
    0x1A8C9108, 0x6B08015F, 0x54000563, 0x52805548, 0x7106053F, 0x54000503, 0x14000008, 0x7100515F,
    0x540004A3, 0x7100CD5F, 0x54FFFF23, 0x52804708, 0x7107393F, 0x54000403, 0xA9402EAA, 0xA9032FEA,
    0xA9412EAA, 0xA9042FEA, 0xA9422EAA, 0xA9052FEA, 0xA9432EAA, 0xA9062FEA, 0xA9442EAA, 0xA9072FEA,
    0xA9452EAA, 0xA9082FEA, 0xA9462EAA, 0xA9092FEA, 0xA9422FEA, 0xA9022EAA, 0x94000012, 0xA9432FEA,
    0xA9002EAA, 0xA9442FEA, 0xA9012EAA, 0xA9452FEA, 0xA9022EAA, 0xA9462FEA, 0xA9032EAA, 0xA9472FEA,
    0xA9042EAA, 0xA9482FEA, 0xA9052EAA, 0xA9492FEA, 0xA9062EAA, 0xA9417BF5, 0xA8CB53F3, 0xD65F03C0,
    0xF81C0FF8, 0xA9015BF7, 0xA90253F5, 0xA9037BF3, 0x143BB63D, 0xD51B4209, 0x79406808, 0x79406409,
    0x143BAB3B,
)

STAGE2D_BH02D_WORDS = (
    0x9438DA10, 0xD102C3FF, 0xA90007E0, 0xA9010FE2, 0xA90217E4, 0xA9031FE6, 0xA90427E8, 0xA9052FEA,
    0xA90637EC, 0xA9073FEE, 0xA90847F0, 0xD53B4208, 0xA9097BE8, 0xF90053F2, 0xD2838D10, 0xF2A090B0,
    0xF2C00150, 0xB9405A08, 0x7100191F, 0x54004661, 0xF9400208, 0xB4004628, 0xF944F108, 0xB40045E8,
    0xB96C9509, 0x7100193F, 0x54004581, 0xD2920011, 0xF2A09711, 0xF2C00151, 0xB9411F09, 0xB940610A,
    0x6B0A013F, 0x540044A1, 0x51000D2A, 0x7100055F, 0x5100312A, 0x7A418940, 0x7A468924, 0x540043E1,
    0x910003EB, 0xC85FFE2A, 0xB500436A, 0xC8097E2B, 0x35004349, 0xA9BB53F3, 0xA9015BF5, 0xA90263F7,
    0xA9036BF9, 0xA90473FB, 0x91002229, 0xC8DFFD39, 0x92400328, 0xD280E009, 0x9104022A, 0x9B092917,
    0xD2400108, 0x9B092913, 0xD5033BBF, 0x9100622A, 0xC8DFFD4A, 0xB400006A, 0xCA19014A, 0x37003FEA,
    0xF9004A7F, 0xF900127F, 0xF9000A7F, 0xF900167F, 0x9100C228, 0xC8DFFD08, 0xF9004268, 0xB9411F09,
    0xB9005A69, 0x3944E609, 0x35000049, 0xF900163F, 0xB947D2C4, 0x51000485, 0x71018CBF, 0x54003D28,
    0xB9406A00, 0xB9407201, 0xF940031A, 0x3100041F, 0x54000160, 0x52800346, 0xB9403347, 0xB9405B48,
    0x6B0000FF, 0x7A410100, 0x540004C0, 0x9101435A, 0x710004C6, 0x54FFFF21, 0x35003B41, 0xAA1F03FA,
    0xAA1F03E0, 0xF9400301, 0xF9400702, 0x8B140042, 0x52800343, 0x52805C05, 0x3940A026, 0x710068DF,
    0x54000242, 0x9B0508C6, 0xB9403027, 0xB942ACC8, 0xB9403429, 0xB940542A, 0x6B0800FF, 0x7A420920,
    0x7A420940, 0x54000121, 0x7941A8C8, 0x7941ACC9, 0x9B097D08, 0x7941B0C9, 0xAA098108, 0xEB00011F,
    0x9A9A803A, 0x9A808100, 0x91014021, 0x71000463, 0x54FFFD41, 0xB400377A, 0xB9403347, 0xB9405B48,
    0x37F83707, 0x3940A346, 0x710068DF, 0x540036A2, 0x9100835A, 0xF9400701, 0x8B150022, 0x8B140023,
    0x52805C05, 0x9B050CDB, 0xB942AF69, 0x6B07013F, 0x54003581, 0xB942B369, 0x7100213F, 0x54003521,
    0xB942CB69, 0x7100093F, 0x540034C1, 0xF9407369, 0xF9004E69, 0xB9002267, 0xB9006268, 0xB9002E66,
    0xA9036A61, 0xAA1B03E3, 0xB9429869, 0x7100093F, 0x54003388, 0x9108C06B, 0x9103506C, 0x7100053F,
    0x9A8B018B, 0x9109906C, 0x7100093F, 0x9A8B018B, 0x79C0016B, 0x7100017F, 0x5400324D, 0xB942A069,
    0x7100093F, 0x54000148, 0x9108D06C, 0x9103406D, 0x7100053F, 0x9A8C01AC, 0x9109806D, 0x7100093F,
    0x9A8C01AC, 0xB9400188, 0x14000002, 0x12800008, 0xB9006668, 0xAA1603E3, 0x2A1F03E7, 0x2A1F03E8,
    0x52800029, 0x2A0403EA, 0xB841446D, 0x710069BF, 0x54002F82, 0x1ACD212D, 0x0A0701AE, 0x2A0E0108,
    0x2A0D00E7, 0x7100054A, 0x54FFFF01, 0xAA1603E3, 0xAA1F03E0, 0xAA1F03E1, 0xAA1F03EE, 0xAA1F03EF,
    0x29402869, 0x6B06015F, 0x54000801, 0x1AC9250A, 0x37002D8A, 0x2941B06A, 0x7100315F, 0x7A410980,
    0x54002D01, 0x9B050929, 0xB942B12A, 0x7100315F, 0x54002C81, 0xB942C92A, 0x7100095F, 0x54002C21,
    0xB942A12A, 0x7100055F, 0x54002BC1, 0xB942992A, 0x7100055F, 0x54002B61, 0x7941B52A, 0x7100055F,
    0x540000C0, 0x3940334A, 0xB940006C, 0x6B0C015F, 0x54002A81, 0x14000025, 0x3940012A, 0x3941012C,
    0x2A0C014A, 0x350029EA, 0x79C1B12A, 0x37F829AA, 0x79C1A92A, 0x79C1AD2C, 0x7100015F, 0x7A40C984,
    0x5400290D, 0xB942B52A, 0x1100054A, 0x7100215F, 0x54002888, 0xB942AD2A, 0xB940226C, 0x3100055F,
    0x7A4C1144, 0x540027E1, 0x79C1A12A, 0xB50000C0, 0xAA0903E0, 0xAA0903E1, 0xAA0303EE, 0xAA0303EF,
    0x1400000A, 0x79C1A00C, 0x6B0C015F, 0x540026A0, 0x9A80B120, 0x9A8EB06E, 0x79C1A02C, 0x6B0C015F,
    0x9A81C121, 0x9A8FC06F, 0x91005063, 0x71000484, 0x54FFF781, 0xB4002560, 0x2A1F03FC, 0xB94016E8,
    0x34000788, 0xB94022E9, 0xB940226A, 0x6B0A013F, 0x540003C1, 0xB94062E9, 0xB940626A, 0x6B0A013F,
    0x54000681, 0xF94042E9, 0xF940426A, 0xEB0A013F, 0x54000601, 0xA9432AE9, 0xA943366C, 0xEB0C013F,
    0xFA4D0140, 0x54000561, 0x2A0803FC, 0xF9404AE9, 0xF9004A69, 0x3944E609, 0x340004C9, 0x91008229,
    0xC8DFFD29, 0xD342FD2A, 0xEB19015F, 0xB94012EA, 0x12000529, 0x1A8A0129, 0xB9001269, 0x7100013F,
    0x1A89039C, 0x1400001B, 0xEB01001F, 0x54000320, 0x913C0229, 0x5280008A, 0xB940226C, 0xB940626D,
    0xAA0D818C, 0xF940192D, 0xCB0D032D, 0xF10049BF, 0xF940012D, 0xFA4C91A0, 0xF940052D, 0xF940427E,
    0xFA5E01A0, 0xF940092D, 0xFA5A01A0, 0xF9400D2D, 0xF9401A7E, 0xFA5E01A0, 0x540000A0, 0x91010129,
    0x7100054A, 0x54FFFE01, 0x14000002, 0xB940213C, 0xEB01001F, 0x54000FA0, 0x79C1A008, 0x79C1A029,
    0x4B08012A, 0x6B0B015F, 0x54001CCC, 0x0B09010A, 0x13017D4A, 0x350002FC, 0xEB0F01DF, 0x1A9F97FC,
    0x1100079C, 0x39403349, 0x7100693F, 0x54000962, 0x9B050929, 0xB942AD28, 0xB940226C, 0x6B0C011F,
    0x540008C1, 0xB942B128, 0x7100311F, 0x54000861, 0xB942A128, 0x7100051F, 0x54000801, 0x79C1A129,
    0x6B0A013F, 0x1A9FD7FC, 0x1100079C, 0x1400003B, 0xB9401268, 0x35000728, 0x7981A008, 0x7981A409,
    0x7981A02A, 0x7981A42B, 0x7980CA6C, 0x7980CE6D, 0xCB0A011E, 0xCB0B0123, 0xCB0C0108, 0xCB0D0129,
    0xCB0C014A, 0xCB0D016B, 0x9B1E7D08, 0x9B032128, 0x9B1E7D4A, 0x9B03296A, 0xF100011F, 0xDA885508,
    0xF100015F, 0xDA8A554A, 0xD28000A9, 0xD280012B, 0x9B097D0C, 0x9B0B7D4D, 0xEB0D019F, 0x52800047,
    0x540000C8, 0x9B097D4C, 0x9B0B7D0D, 0xEB0D019F, 0x540002C9, 0x52800027, 0x6B1C00FF, 0x54000260,
    0x91014260, 0x942AC44D, 0xB94001C0, 0xB94001E1, 0x52805C03, 0x9B030800, 0x9B030821, 0xF9404A68,
    0xF9402A69, 0xB4000168, 0xD1000508, 0xEB08012A, 0x540000C3, 0x52835028, 0x72A000C8, 0xEB08015F,
    0x540000C3, 0x2A0703FC, 0xF9004A7F, 0x14000003, 0x91000529, 0xF9004A69, 0xB900167C, 0x52800028,
    0xB9002668, 0xB9006A68, 0xA9040660, 0x7100079F, 0x9A8F01CE, 0xB947D2C8, 0xAA1603E9, 0xB940052A,
    0x6B06015F, 0xFA4E0124, 0x54000040, 0xB900113F, 0x91005129, 0x71000508, 0x54FFFF21, 0x91040262,
    0x910F8263, 0x528005C4, 0xA8C11805, 0xA8811845, 0xA8C11825, 0xA8811865, 0x71000484, 0x54FFFF61,
    0x91040260, 0x9438D3EA, 0x910F8260, 0x9438D3E8, 0xB9402268, 0xB903AE68, 0xB9068E68, 0x91014260,
    0x942AC416, 0x14000056, 0x34000DDC, 0xB9406AE9, 0x11000529, 0x71004D3F, 0x54000D48, 0xB9006A69,
    0xB9406669, 0xB900A269, 0xB94066E9, 0xB9006669, 0x910402E1, 0x91040262, 0x52800B83, 0xA8C11424,
    0xA8811444, 0x71000463, 0x54FFFFA1, 0x9102826C, 0x7981A001, 0x7981A402, 0x79800183, 0x79800584,
    0x7980CAE5, 0x7980CEE6, 0xAA040067, 0xAA0500E7, 0xAA0600E7, 0xB7F802E7, 0xCB050063, 0xCB060084,
    0xCB030021, 0xCB040042, 0x7983A2E3, 0x7983A6E4, 0x798962E5, 0x798966E6, 0xCB030023, 0xCB040044,
    0xCB050025, 0xCB060046, 0x9B037C63, 0x9B040C83, 0x9B057CA5, 0x9B0614C5, 0x7100079F, 0x9A850067,
    0x9A8300A8, 0xEB0800FF, 0x5400048D, 0x1400000F, 0x910402E3, 0x910F82E4, 0x7100079F, 0x9A840063,
    0x7981A064, 0x7981A465, 0xCB040021, 0xCB050042, 0x9B017C21, 0x9B020441, 0x8B0B096B, 0x9B0B7D6B,
    0xEB01197F, 0x540002A2, 0xB9402AE8, 0x11000508, 0x7100111F, 0x540001A2, 0xB9002A68, 0xAA1603EA,
    0xB947D2CB, 0xB9402E6C, 0xB940054D, 0x6B0D019F, 0x54000041, 0xB900115F, 0x9100514A, 0x7100056B,
    0x54FFFF41, 0x14000005, 0xB9401268, 0x35000068, 0x52800068, 0x4B1C011C, 0xB900167C, 0xB9402268,
    0xB9406269, 0xAA098108, 0x913C022A, 0x5280008B, 0xF940014C, 0xEB08019F, 0x54000140, 0x9101014A,
    0x7100056B, 0x54FFFF61, 0xB9403A2B, 0x913C022A, 0x8B0B194A, 0x1100056B, 0x1200056B, 0xB9003A2B,
    0xF940426C, 0xA9003148, 0xF9401A6C, 0xA901315A, 0xB900215C, 0x9100072C, 0xF900194C, 0x14000002,
    0xF9000A7F, 0x91000739, 0xF9004679, 0xD5033BBF, 0x91002228, 0xC89FFD19, 0xA9415BF5, 0xA94263F7,
    0xA9436BF9, 0xA94473FB, 0xA8C553F3, 0xC89FFE3F, 0x14000002, 0xD5033F5F, 0xF94053F2, 0xA9497BE8,
    0xD51B4208, 0xA94007E0, 0xA9410FE2, 0xA94217E4, 0xA9431FE6, 0xA94427E8, 0xA9452FEA, 0xA94637EC,
    0xA9473FEE, 0xA94847F0, 0x9102C3FF, 0xD291831E, 0xF2A8039E, 0x17FFF4B1, 0xD102C3FF, 0xA90007E0,
    0xA9010FE2, 0xA90217E4, 0xA9031FE6, 0xA90427E8, 0xA9052FEA, 0xA90637EC, 0xA9073FEE, 0xA90847F0,
    0xD53B4208, 0xA9097BE8, 0xF90053F2, 0x710019DF, 0x54000201, 0xD2920011, 0xF2A09711, 0xF2C00151,
    0xB9406168, 0x9100C229, 0xC8DFFD2A, 0xB9405B0C, 0x7100199F, 0x7A480140, 0x540000C0, 0xD360FD4A,
    0x9100054A, 0xAA0A810A, 0xF900163F, 0xC89FFD2A, 0xF94053F2, 0xA9497BE8, 0xD51B4208, 0xA94007E0,
    0xA9410FE2, 0xA94217E4, 0xA9431FE6, 0xA94427E8, 0xA9452FEA, 0xA94637EC, 0xA9473FEE, 0xA94847F0,
    0x9102C3FF, 0xB9005B0E, 0x143CBA88, 0xD10643FF, 0xD102C3FF, 0xA90007E0, 0xA9010FE2, 0xA90217E4,
    0xA9031FE6, 0xA90427E8, 0xA9052FEA, 0xA90637EC, 0xA9073FEE, 0xA90847F0, 0xD53B4208, 0xA9097BE8,
    0xF90053F2, 0xD2838D10, 0xF2A090B0, 0xF2C00150, 0xB9405A08, 0x7100191F, 0x54000381, 0xF9400208,
    0xB4000348, 0xF944F108, 0xB4000308, 0xB96C9509, 0x7100193F, 0x540002A1, 0xD2920011, 0xF2A09711,
    0xF2C00151, 0x9102C3EA, 0x9100422B, 0xC85FFD69, 0xB50001A9, 0xC8097D6A, 0x35000189, 0x9100222C,
    0xC8DFFD88, 0x9100622D, 0xC89FFDA8, 0xD5033BBF, 0xC8DFFD89, 0xEB08013F, 0x54000080, 0xC89FFDBF,
    0x14000002, 0xD5033F5F, 0xF94053F2, 0xA9497BE8, 0xD51B4208, 0xA94007E0, 0xA9410FE2, 0xA94217E4,
    0xA9431FE6, 0xA94427E8, 0xA9452FEA, 0xA94637EC, 0xA9473FEE, 0xA94847F0, 0x9102C3FF, 0x143CBE8B,
    0xD102C3FF, 0xA90007E0, 0xA9010FE2, 0xA90217E4, 0xA9031FE6, 0xA90427E8, 0xA9052FEA, 0xA90637EC,
    0xA9073FEE, 0xA90847F0, 0xD53B4208, 0xA9097BE8, 0xF90053F2, 0xD2920011, 0xF2A09711, 0xF2C00151,
    0x9100422B, 0xC8DFFD69, 0x9102C3EA, 0xEB0A013F, 0x54000081, 0x9100622A, 0xC89FFD5F, 0xC89FFD7F,
    0xF94053F2, 0xA9497BE8, 0xD51B4208, 0xA94007E0, 0xA9410FE2, 0xA94217E4, 0xA9431FE6, 0xA94427E8,
    0xA9452FEA, 0xA94637EC, 0xA9473FEE, 0xA94847F0, 0x9102C3FF, 0x910643FF, 0x143CC293, 0x54000041,
    0x143CBCD0, 0xD102C3FF, 0xA90007E0, 0xA9010FE2, 0xA90217E4, 0xA9031FE6, 0xA90427E8, 0xA9052FEA,
    0xA90637EC, 0xA9073FEE, 0xA90847F0, 0xD53B4208, 0xA9097BE8, 0xF90053F2, 0x7100087F, 0x540011A1,
    0xD2959608, 0xF2A821E8, 0xEB0803DF, 0x54001121, 0xD2838D10, 0xF2A090B0, 0xF2C00150, 0xB9405A08,
    0x7100191F, 0x54001061, 0xF9400208, 0xB4001028, 0xF944F108, 0xB4000FE8, 0xB96C9509, 0x7100193F,
    0x54000F81, 0xD2920011, 0xF2A09711, 0xF2C00151, 0x91004228, 0xC8DFFD08, 0x910583E9, 0xEB09011F,
    0x54000120, 0x91030129, 0xEB09011F, 0x54000E21, 0xF940AFEA, 0xD299650B, 0xF2A821EB, 0xEB0B015F,
    0x54000D81, 0x9100622A, 0xC8DFFD4A, 0xB4000D2A, 0x9240014B, 0xD280E00C, 0x9104022F, 0x9B0C3D6F,
    0xF94045EB, 0xEB0A017F, 0x54000C41, 0xB94025EB, 0x34000C0B, 0xF94041EB, 0x9100C22C, 0xC8DFFD8C,
    0xEB0C017F, 0x54000B61, 0xA9432DEA, 0xEB0B001F, 0xFA4A0020, 0x54000AE1, 0xB940100A, 0xB94021EB,
    0x6B0B015F, 0x54000A61, 0xB940380A, 0xB94061EB, 0x6B0B015F, 0x540009E1, 0x3940200A, 0xB9402DEB,
    0x6B0B015F, 0x54000961, 0x52805C0B, 0x9B0B054A, 0x528AC80C, 0x72A0004C, 0x8B0C014A, 0xB942AD4B,
    0xB94021EC, 0x6B0C017F, 0xB942B14B, 0x7A480960, 0xB942C94B, 0x7A420960, 0xF940714B, 0xF9404DEC,
    0xFA4C0160, 0x54000761, 0x9102A3E0, 0x942AC293, 0x910141E0, 0x9102A3E1, 0x942AC297, 0x5289EFE9,
    0x72A00249, 0x6B09001F, 0x54000648, 0xF94003E0, 0x39403009, 0x7100693F, 0x540005C2, 0x52805C0A,
    0xF94007EB, 0x52902C0C, 0x72A0006C, 0x8B0C016B, 0x9B0A2D29, 0xB942B12A, 0xB942C92B, 0x7100315F,
    0x7A420960, 0x54000461, 0xB942AD2A, 0xB94021EB, 0x3100055F, 0x7A4B1144, 0x540003C1, 0xF940692A,
    0xF940712B, 0x910F81E0, 0xF940E9EC, 0xF940F1ED, 0xEB0C015F, 0xFA4D0160, 0x540000E0, 0xF94259EC,
    0xF94261ED, 0xEB0C015F, 0xFA4D0160, 0x54000221, 0x910401E0, 0xF90003E0, 0xF94053F2, 0xA9497BE8,
    0xD51B4208, 0xA94007E0, 0xA9410FE2, 0xA94217E4, 0xA9431FE6, 0xA94427E8, 0xA9452FEA, 0xA94637EC,
    0xA9473FEE, 0xA94847F0, 0x9102C3FF, 0xD65F03C0, 0xF94053F2, 0xA9497BE8, 0xD51B4208, 0xA94007E0,
    0xA9410FE2, 0xA94217E4, 0xA9431FE6, 0xA94427E8, 0xA9452FEA, 0xA94637EC, 0xA9473FEE, 0xA94847F0,
    0x9102C3FF, 0x143CBCE9, 0xD102C3FF, 0xA90007E0, 0xA9010FE2, 0xA90217E4, 0xA9031FE6, 0xA90427E8,
    0xA9052FEA, 0xA90637EC, 0xA9073FEE, 0xA90847F0, 0xD53B4208, 0xA9097BE8, 0xF90053F2, 0xD2838D10,
    0xF2A090B0, 0xF2C00150, 0xB9405A08, 0x7100191F, 0x54001061, 0xF9400208, 0xB4001028, 0xF944F108,
    0xB4000FE8, 0xB96C9509, 0x7100193F, 0x54000F81, 0xD2920011, 0xF2A09711, 0xF2C00151, 0x91004228,
    0xC8DFFD08, 0x9105C3E9, 0xEB08013F, 0x54000E81, 0x9100622A, 0xC8DFFD4A, 0xB4000E2A, 0x9240014B,
    0xD280E00C, 0x9104022F, 0x9B0C3D6F, 0xF94045EB, 0xEB0A017F, 0x54000D41, 0xB94025EB, 0x34000D0B,
    0xF94041EB, 0x9100C22C, 0xC8DFFD8C, 0xEB0C017F, 0x54000C61, 0xF9401DE8, 0xEB16011F, 0x54000C01,
    0xF9407BE8, 0x910F81E9, 0xEB09011F, 0x54000080, 0x910401E9, 0xEB09011F, 0x54000B21, 0xF94077E9,
    0x79C1A12A, 0x79C1A10B, 0x6B0B015F, 0x1A9FD7EC, 0x1100058C, 0xB900ABEC, 0x3944E609, 0x34000549,
    0x9100A229, 0xC8DFFD20, 0xB94021EA, 0xB94061EB, 0xB9406A0D, 0xB940720E, 0x6B0D015F, 0x7A4E0160,
    0x54000421, 0xD360FC09, 0x7100001F, 0x7A4A1124, 0x540003A1, 0x7100001F, 0x1A800300, 0x51000409,
    0x7100053F, 0x54000308, 0x9102C3E1, 0x910363E2, 0x2A1703E3, 0x943CC722, 0xD2920011, 0xF2A09711,
    0xF2C00151, 0x7100081F, 0x52800028, 0x1A883508, 0xB940ABEC, 0x52800069, 0x4B0C0129, 0x7100051F,
    0x1A89018A, 0x9100A229, 0xC89FFD3F, 0x91006229, 0xC8DFFD29, 0xAA09094A, 0x91008229, 0xC89FFD2A,
    0x14000006, 0xB94015EA, 0x340002EA, 0x6B0A019F, 0x52800028, 0x1A880508, 0x2A0803F7, 0xA94EABE9,
    0x7100051F, 0x9A8A0129, 0xF9000329, 0xF94053F2, 0xA9497BE8, 0xD51B4208, 0xA94007E0, 0xA9410FE2,
    0xA94217E4, 0xA9431FE6, 0xA94427E8, 0xA9452FEA, 0xA94637EC, 0xA9473FEE, 0xA94847F0, 0x9102C3FF,
    0x143CC386, 0xF94053F2, 0xA9497BE8, 0xD51B4208, 0xA94007E0, 0xA9410FE2, 0xA94217E4, 0xA9431FE6,
    0xA94427E8, 0xA9452FEA, 0xA94637EC, 0xA9473FEE, 0xA94847F0, 0x9102C3FF, 0x143CC347, 0xF94053F2,
    0xA9497BE8, 0xD51B4208, 0xA94007E0, 0xA9410FE2, 0xA94217E4, 0xA9431FE6, 0xA94427E8, 0xA9452FEA,
    0xA94637EC, 0xA9473FEE, 0xA94847F0, 0x9102C3FF, 0x34000058, 0x143CC2E0, 0x143CC2F4, 0xD102C3FF,
    0xA90007E0, 0xA9010FE2, 0xA90217E4, 0xA9031FE6, 0xA90427E8, 0xA9052FEA, 0xA90637EC, 0xA9073FEE,
    0xA90847F0, 0xD53B4208, 0xA9097BE8, 0xF90053F2, 0xD2838D10, 0xF2A090B0, 0xF2C00150, 0xB9405A08,
    0x7100191F, 0x54000201, 0xF9400208, 0xB40001C8, 0xF944F108, 0xB4000188, 0xB96C9509, 0x7100193F,
    0x54000121, 0xD2920011, 0xF2A09711, 0xF2C00151, 0xB94043E9, 0xB9406A0B, 0xAA0B8129, 0x9100A22A,
    0xC89FFD49, 0xF94053F2, 0xA9497BE8, 0xD51B4208, 0xA94007E0, 0xA9410FE2, 0xA94217E4, 0xA9431FE6,
    0xA94427E8, 0xA9452FEA, 0xA94637EC, 0xA9473FEE, 0xA94847F0, 0x9102C3FF, 0xB9013F28, 0x143CC4A5,
)

BASE_VA = int(NOR["eg_va"], 16)
HOOKS = PATCH_MANIFEST["external_hooks"]
RX = PATCH_MANIFEST["rx_text"]
BSS = PATCH_MANIFEST["bss"]
BH = PATCH_MANIFEST["bh"]
AF_WORDS = {
    "stage2a": STAGE2A_PATCH2_WORDS,
    "stage2b2_roi": STAGE2B2_ROI_WORDS,
    "stage2d_bh02d": STAGE2D_BH02D_WORDS,
}


# SHA-256 pairs (MAIN, SAPLUGIN v6) are offline regression references only.
RELEASE_DIGESTS = {
    "z8-full": (
        "60b7080989edc992b308ee1f80017ad12f5de77f32e6c4a13dfd7da615444ed5",
        "dab36e81f251eca3a091725d9c2333618941769e575e652e193964d71eb6cb0a",
    ),
    "z8-full-g20_30": (
        "54e8b5cebab30f6dc13187ab43b4dc57f67ac53a6b368311de6f822c13e0bf59",
        "65cbfac3911873430eecf5ff6b0a9d60d179dac2ba1c08df3f899f3ec24d3d16",
    ),
    "z8-core": (
        "792b598578b065f3b50c133e15d7006678cd619f4ba2d1e18d3971efc3d29be2",
        "54d41cb74beed6f4767c7e024ae224458fa934f7e16a1b744587502874a189ab",
    ),
    "z8-model-only": (
        "10ca40154eec3c1b36de7144c8e0b69d2b53d83451a1ea13ad405b74503e86ff",
        "20418d5843b46d88643f3ccaeb521ca2efa841cc5884d576e605235ff0a14f6d",
    ),
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _offset(span):
    return int(span["eg_offset"], 16)


def _span(span):
    start = _offset(span)
    return slice(start, start + span["size"])


def _unit(off):
    return (NOR_EG_BASE + off) // NOR_UNIT


def _va(off):
    data = PATCH_MANIFEST["data"]
    if _offset(data) <= off < _offset(data) + data["size"]:
        return int(data["va"], 16) + off - _offset(data)
    return int(NOR["eg_va"], 16) + off


def _guard(buf, layer, span):
    off = _offset(span)
    expected = span.get("pre_sha256") or span["stock_sha256"]
    actual = _sha(buf[_span(span)])
    if actual == expected:
        return
    if layer.startswith("ui_"):
        hint = "Retry with --no-ui."
    elif layer.startswith("stage2b1"):
        hint = "Retry with --no-ba2 (stock-safe rank gates)."
    elif layer in AF_WORDS:
        hint = "Retry with --no-af-hooks."
    elif layer.startswith(("base-eg", "stack-zplugin", "stack-base")):
        hint = "Use a Z8 C 3.11 base with the stock boot entry and MMU/BSS layout."
    else:
        hint = "Use a base that leaves slot 754 and its rank table untouched."
    raise PatchConflictError(
        f"{layer}: VA {_va(off):#x}, EG+{off:#x}, NOR unit {_unit(off)}, "
        f"{span['size']} B pre-hash expected {expected}, actual {actual}. {hint}"
    )


def _read_main(path):
    sizes = (EG_LEN, EG_LEN + 2)
    _require(path.stat().st_size in sizes, f"Expected Z8 MAIN ({EG_LEN:,} B or +2 B trailer)")
    data = path.read_bytes()
    _require(len(data) in sizes, "MAIN size changed while reading")
    return data


def load_stock_eg(*, p0_path=None, eg_path=None):
    _require((p0_path is None) != (eg_path is None), "Provide exactly one of --p0 or --eg")
    if p0_path is not None:
        _require(p0_path.stat().st_size == 128 << 20, "Expected 128 MiB Z8 P0")
        with p0_path.open("rb") as source:
            source.seek(NOR_EG_BASE)
            stock = source.read(EG_LEN)
    else:
        stock = _read_main(eg_path)[:EG_LEN]
    actual = _sha(stock)
    _require(actual == EG_STOCK_SHA256, f"Stock Z8 C 3.11 MAIN SHA-256 mismatch: {actual}")
    return stock


def replay_zplugin(path: Path, stock_eg: bytes) -> bytes:
    """Materialize only the strict verifier's stock-bound v6 result."""
    try:
        verified = mksappatch.verify_patch(path, original=stock_eg, **PACK_ARGS)
    except ValueError as exc:
        raise ValueError(f"Expected Z8 C 3.11 SAPLUGIN v6 nor-eg: {exc}") from None
    _require(verified.records > 0, "Empty stack plugin")
    base = bytearray(stock_eg)
    record = mksappatch.RECORD
    with path.open("rb") as table, path.open("rb") as data:
        table.seek(mksappatch.HEADER.size)
        data.seek(table.tell() + verified.records * record.size)
        for _ in range(verified.records):
            raw = table.read(record.size)
            _require(len(raw) == record.size, "Stack table changed during replay")
            _, size, off, pos, _, _ = record.unpack(raw)
            _require(pos == data.tell() and off + size <= len(base), "Stack record changed during replay")
            value = data.read(size)
            _require(len(value) == size, "Stack data truncated during replay")
            base[off:off + size] = value
    _require(hashlib.sha256(base).digest() == verified.expected_hash, "Stack result changed during replay")
    return bytes(base)


def load_base(stock, stack_zplugin=None, base_eg=None):
    _require(stack_zplugin is None or base_eg is None, "--stack-zplugin and --base-eg are mutually exclusive")
    path = stack_zplugin or base_eg
    if stack_zplugin:
        # Bind provenance and replay to the same immutable snapshot.
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / "input.zplugin"
            digest = hashlib.sha256()
            with path.open("rb") as src, snapshot.open("wb") as dst:
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    digest.update(chunk)
                    dst.write(chunk)
            base = replay_zplugin(snapshot, stock)
        _guard_boot(base, "stack-zplugin")
        source, sha = "stack-zplugin", digest.hexdigest()
    elif base_eg:
        raw = _read_main(path)
        base = raw[:EG_LEN]
        _guard_boot(base, "base-eg")
        source, sha = "base-eg", _sha(raw)
    else:
        base, source, sha = stock, None, None
    return base, dict(stack_source=source, stack_input_name=path.name if path else None,
                      stack_input_sha256=sha)


def _guard_boot(base, source="stack-base"):
    """Keep the raw MAIN boot identity check, normalizing only page-sized growth."""
    anchors = PATCH_MANIFEST["boot_anchors"]
    _guard(base, f"{source} entry", anchors["entry"])
    header = bytearray(base[:0x8160])
    length, = struct.unpack_from("<Q", header, 0x80E8)
    initial = int(BSS["stock_len"], 16)
    if length > initial + int(BSS["upward_headroom"], 16):
        raise PatchConflictError("Base .bss already exceeds the Z8 boot stack limit. "
                                 "Use a safe base before retrying with --no-af-hooks.")
    if length >= initial and length % BSS["page_size"] == 0:
        struct.pack_into("<Q", header, 0x80E8, initial)
    _guard(header, f"{source} mmu_bss", anchors["mmu_bss"])


def allocate_bss_page(buf):
    """Append one cleared page without moving the boot page tables into stack 0."""
    off, old, va = struct.unpack_from("<3Q", buf, 0x80E0)
    page = BSS["page_size"]
    if (off != int(BSS["stock_off"], 16) or va != int(BSS["stock_va"], 16)
            or old < int(BSS["stock_len"], 16) or old % page):
        raise PatchConflictError("Unsupported Z8 .bss descriptor at EG+0x80e0. Retry with --no-af-hooks.")
    for key, addr in BSS["boot_fields"].items():
        if struct.unpack_from("<Q", buf, int(addr, 16) - BASE_VA)[0] != int(BSS[key], 16):
            raise PatchConflictError(f"Unexpected boot {key} at {addr}. Retry with --no-af-hooks.")
    new = old + page
    root = int(BSS["ram_base"], 16) + ((off + new + page + 0x3FFF) & ~0x3FFF)
    pool_end = root + int(BSS["root_len"], 16) + int(BSS["pool_len"], 16)
    gap = int(BSS["stack0_va"], 16) - pool_end
    if gap < 0:
        raise PatchConflictError(f"Z8 .bss {old:#x} -> {new:#x} boot stack collision "
                                 f"(headroom {gap:#x}). Retry with --no-af-hooks.")
    struct.pack_into("<Q", buf, 0x80E8, new)
    return dict(bss_allocation_mode="upward", old_bss_len=hex(old), new_bss_len=hex(new),
                page_va=hex(va + old), root_pa=hex(root), pool_end=hex(pool_end), stack_gap=hex(gap))


def _shared_bss_offsets(stock, base, patched, allocation):
    descriptor = slice(0x80E0, 0x80F8)
    if not allocation:
        return set()
    boot = bytearray(base[:0x8160])
    if allocate_bss_page(boot) != allocation or patched[descriptor] != boot[descriptor]:
        raise PatchConflictError("Unverified shared .bss descriptor at EG+0x80e0")
    return {i for i in range(descriptor.start, descriptor.stop) if stock[i] != base[i] != boot[i]}


def _find_caves(stock, base):
    start = int(RX["scan_start"], 16)
    limit = min(int(RX["end_limit_exclusive"], 16), int(RX["va"], 16) + int(RX["length"], 16),
                BASE_VA + len(base), BASE_VA + len(stock))
    guard, align, reach = RX["guard"], RX["alignment"], RX["branch_range_bytes"]
    sites = [int(h["va"], 16) for h in HOOKS]
    first, last = max(sites) - reach, min(sites) + reach
    used = []
    locations = {}
    for name in AF_WORDS:
        spec = LAYERS[name]["cave"]
        size = spec["size"]
        zeros = bytes(size + 2 * guard)
        # Prefer the two emulated layouts, then search every aligned RX slot.
        for va in chain((int(spec[k], 16) for k in ("preferred_va", "fallback_va")), range(start, limit, align)):
            end = va + size
            if va < start or va % align or end + guard > limit:
                continue
            if va < first or end > last:
                continue
            if any(va - guard < hi and end + guard > lo for lo, hi in used):
                continue
            off = va - BASE_VA - guard
            if stock.startswith(zeros, off) and base.startswith(zeros, off):
                used.append((va, end))
                locations[name] = va
                break
        else:
            raise PatchConflictError(f"No guarded RX space for {name}. Retry with --no-af-hooks.")
    return locations


def _pack_words(words):
    return struct.pack(f"<{len(words)}I", *words)


def _link_caves(locations, page):
    streams = {}
    for name, words in AF_WORDS.items():
        spec = LAYERS[name]["cave"]
        _require(len(words) * 4 == spec["size"] and _sha(_pack_words(words)) == spec["sha256"],
                 f"{name} stream mismatch")
        streams[name] = list(relocate_cave_words(words, int(spec["preferred_va"], 16), locations[name]))
    parent, bh = streams["stage2a"], streams["stage2d_bh02d"]
    a, d = locations["stage2a"], locations["stage2d_bh02d"]
    branch = int(BH["parent_branch_offset"], 16)
    old_return = int(LAYERS["stage2a"]["cave"]["preferred_va"], 16) + branch + 4
    new_return = a + branch + 4
    _require(branch_target(a + branch, parent[branch // 4]) == int(BH["parent_selector_va"], 16),
             "Unexpected Stage 2A selector")
    parent[branch // 4] = encode_branch(a + branch, d)
    lr = int(BH["restore_lr_offset"], 16)
    rewrite_movz_movk(bh, lr // 4, 2, old_return, new_return)
    _require(branch_target(d + lr + 8, bh[lr // 4 + 2]) == old_return, "Unexpected BH return")
    bh[lr // 4 + 2] = encode_branch(d + lr + 8, new_return)
    for off in BH["bss_mov_offsets"]:
        rewrite_movz_movk(bh, int(off, 16) // 4, 3, int(BH["bss_page_va"], 16), page)
    return {name: _pack_words(words) for name, words in streams.items()}


def plan_af(stock, base):
    for hook in HOOKS:
        _guard(base, hook["layer"], hook)
    for name in AF_WORDS:
        for guard in LAYERS[name].get("guards", ()):
            _guard(base, name, guard)
    _guard_boot(base)
    allocation = allocate_bss_page(bytearray(base[:0x8160]))
    return _find_caves(stock, base), allocation


def apply_af(buf, locations, allocation):
    streams = _link_caves(locations, int(allocation["page_va"], 16))
    _require(allocate_bss_page(buf) == allocation, "Boot layout changed after preflight")
    caves = {}
    for name, raw in streams.items():
        va = locations[name]
        off = va - BASE_VA
        buf[off:off + len(raw)] = raw
        caves[name] = dict(cave_va=hex(va), size=len(raw), sha256=_sha(raw),
                           preferred_va=LAYERS[name]["cave"]["preferred_va"],
                           units=list(range(_unit(off), _unit(off + len(raw) - 1) + 1)))
    for hook in HOOKS:
        target = locations[hook["layer"]] + int(hook["target_offset"], 16)
        word = encode_branch(int(hook["va"], 16), target, hook["link"])
        struct.pack_into("<I", buf, _offset(hook), word)
    return dict(relocated_caves=caves, bss_allocation=allocation)


def check_options(profile, no_ui, no_ba2, no_af_hooks=False):
    _require(profile in RELEASE_DIGESTS, "Unknown Z8 profile")
    if profile == "z8-model-only" and (no_ui or no_ba2 or no_af_hooks):
        raise ValueError("z8-model-only already skips UI, BA2 and AF hooks")
    if profile == "z8-core" and no_af_hooks:
        raise ValueError("z8-core already skips AF hooks")
    return (profile != "z8-model-only" and not no_ui,
            profile != "z8-model-only" and not no_ba2,
            profile.startswith("z8-full") and not no_af_hooks)


def rank_filename(profile, no_ba2):
    if no_ba2 or profile == "z8-model-only":
        return "rank_table_754_v3_3c.bin"
    gates = "g20_30" if profile == "z8-full-g20_30" else "g25_35"
    return f"rank_table_754_v3_3c_designB_valopt_{gates}.bin"


def _targets(ui, ba2):
    """Enumerate writable spans separately from read-only dependencies."""
    for key in ("model_754", "rank_table_754"):
        yield key, LAYERS[key]
    if ba2:
        for i, span in enumerate(BA2["slices"]):
            yield f"stage2b1_ba2_top32 slice {i}", span
    if ui:
        for window in LAYERS["ui_strings"]["windows"]:
            for key in ("index", "text"):
                yield f"ui_strings L{window['lang']} {key}", window[key]
        for icon in LAYERS["ui_icons"]["icons"]:
            for key in ("record", "png"):
                yield f"ui_icons {icon['id']} {key}", icon[key]
        for layer, group, fields in (
            ("ui_menus", "tables", ("rows", "events")),
            ("ui_imenu", "strips", ("enum_slot", "icons", "sids")),
            ("ui_imenu", "grids", ("rows",)),
        ):
            for table in LAYERS[layer][group]:
                for key in fields:
                    yield f"{layer} {table['name']} {key}", table[key]


def guard_targets(base, *, ui, ba2):
    for name, span in _targets(ui, ba2):
        _guard(base, name, span)
    if ba2:
        _guard(base, "stage2b1_ba2_top32 decoder", BA2["decoder"])
    if ui:
        for key in ("tab_dir", "blob_dir"):
            _guard(base, f"ui_strings {key}", LAYERS["ui_strings"][key])


def apply_stage2b1_ba2_top32(buf):
    # Only the replacement data is shared. Offsets and preimages come from Z8.
    start = BA2["units"][0] * NOR_UNIT - NOR_EG_BASE
    unit = slice(start, start + NOR_UNIT)
    pristine = _sha(buf[unit]) == BA2["unit_stock_sha256"]
    for span, (_, size, pre, value) in zip(BA2["slices"], STAGE2B1_BA2_TOP32_SLICES, strict=True):
        _guard(buf, "stage2b1_ba2_top32", span)
        raw = bytes.fromhex(value)
        _require(span["pre_sha256"] == pre and span["size"] == size == len(raw), "BA2 slice mismatch")
        buf[_span(span)] = raw
    post = _sha(buf[_span(BA2["decoder"])])
    _require(post == BA2["decoder_post_sha256"], "Z8 BA2 decoder post-hash mismatch")
    unit_hash = _sha(buf[unit])
    _require(not pristine or unit_hash == BA2["unit_post_sha256"], "Z8 BA2 unit post-hash mismatch")
    return dict(units=BA2["units"], unit499_sha256=unit_hash, decoder_sha256=post, slices=len(BA2["slices"]))


def apply_strings(buf):
    """Keep the terminal index fixed, compensating within each language's window."""
    strings = LAYERS["ui_strings"]
    for window in strings["windows"]:
        index, text = window["index"], window["text"]
        count = index["size"] // 4
        offsets = struct.unpack(f"<{count}I", buf[_span(index)])
        first = strings["sid"] - count + 2
        source = buf[_span(text)]
        rebuilt = bytearray()
        updated = [offsets[0]]
        for sid, a, b in zip(range(first, strings["sid"] + 1), offsets[:-1], offsets[1:], strict=True):
            chunk = source[a - offsets[0]:b - offsets[0]]
            if sid == strings["sid"]:
                chunk = window["replacement"].encode("utf-16le")
            elif sid in window["borrow_sids"]:
                label = chunk.decode("utf-16le")
                _require(";  " in label, f"Missing spacing in SID {sid}")
                spacing = ";   " if window["lang"] == 1 else "; "
                chunk = label.replace(";  ", spacing, 1).encode("utf-16le")
            rebuilt.extend(chunk)
            updated.append(offsets[0] + len(rebuilt))
        _require(updated[-1] == offsets[-1] and len(rebuilt) == len(source), "String window size changed")
        buf[_span(text)] = rebuilt
        struct.pack_into(f"<{count}I", buf, _offset(index), *updated)


def apply_icons(buf, icons_dir):
    records = []
    for spec in LAYERS["ui_icons"]["icons"]:
        path = icons_dir / spec["filename"]
        slot = spec["png"]
        _require(path.stat().st_size <= slot["size"], f"{path.name} exceeds stock slot")
        png = path.read_bytes()
        meta = spec["width"], spec["height"], 8, 0, spec["wbits"]
        _require(parse_png_meta(bytes(buf[_span(slot)])) == meta, f"Stock PNG mismatch for {path.name}")
        w, h, depth, color, bits = parse_png_meta(png)
        _require((w, h, depth, color) == meta[:4] and bits <= spec["wbits"] and len(png) <= slot["size"],
                 f"Invalid dimensions, format, zlib window or size for {path.name}")
        buf[_span(slot)] = png.ljust(slot["size"], b"\0")
        struct.pack_into("<I", buf, _offset(spec["record"]) + 4, len(png))
        records.append(dict(id=spec["id"], filename=path.name, sha256=_sha(png), new_bytes=len(png)))
    return records


def _reorder(buf, span, order, stride, field=0, width=None):
    """Move only the selected field, keeping slot numbers and grid indices fixed."""
    start = _offset(span) + field
    width = width or stride
    _require(stride * len(order) == span["size"] and sorted(order) == list(range(len(order))),
             "Invalid menu permutation")
    values = [buf[i:i + width] for i in range(start, start + span["size"], stride)]
    for new, old in enumerate(order):
        off = start + new * stride
        buf[off:off + width] = values[old]


def apply_menus(buf):
    menus = LAYERS["ui_menus"]
    for table in menus["tables"]:
        _reorder(buf, table["rows"], menus["order"], 44)
        _reorder(buf, table["events"], menus["order"], 8)
    imenu = LAYERS["ui_imenu"]
    order = imenu["order"]
    for strip in imenu["strips"]:
        _reorder(buf, strip["enum_slot"], order, 8, width=4)
        _reorder(buf, strip["icons"], order, 2)
        _reorder(buf, strip["sids"], order, 4)
    for grid in imenu["grids"]:
        _reorder(buf, grid["rows"], order, 24, field=8, width=4)


def _diff(old, new, *, stock=None, allowed=(), shared=()):
    count, units = 0, set()
    idx = 0
    for start, end in mksappatch.changed_runs(old, new):
        if stock is not None:
            if stock[start:end] != old[start:end]:
                for off in range(start, end):
                    if stock[off] != old[off] and off not in shared:
                        raise PatchConflictError(f"Third-party/FurryKON write overlap at VA {_va(off):#x}, "
                                                 f"EG+{off:#x}, NOR unit {_unit(off)}")
            while idx < len(allowed) and allowed[idx][1] <= start:
                idx += 1
            _require(idx < len(allowed) and allowed[idx][0] <= start and end <= allowed[idx][1],
                     f"Unauthorized FurryKON edit at EG+{start:#x}")
        count += end - start
        units.update(range(_unit(start), _unit(end - 1) + 1))
    return count, units


def audit_and_pack(stock, base, patched, out_path, batch: OutputBatch, profile, meta, *, ui, ba2):
    _require(len(stock) == len(base) == len(patched) == EG_LEN, "EG length mismatch during pack")
    allowed = [(_span(s).start, _span(s).stop) for _, s in _targets(ui, ba2)]
    af = "bss_allocation" in meta
    shared = _shared_bss_offsets(stock, base, patched, meta.get("bss_allocation"))
    if af:
        allowed.append((0x80E8, 0x80F0))
        allowed.extend((_offset(h), _offset(h) + 4) for h in HOOKS)
        for name, va in _find_caves(stock, base).items():
            off = va - BASE_VA
            allowed.append((off, off + LAYERS[name]["cave"]["size"]))
    third, tp_units = _diff(stock, base)
    own, fk_units = _diff(base, patched, stock=stock, allowed=sorted(allowed), shared=shared)
    units = sorted(tp_units | fk_units)
    low, high = NOR["safe_units_inclusive"]
    _require(all(low <= u <= high for u in units), f"NOR unit outside safe range {low}..{high}")
    report_path = batch.stage(out_path.with_suffix(".zplugin.json"))
    plugin = batch.stage(out_path)
    result = mksappatch.build_verified(plugin, original=stock, patched=patched, **PACK_ARGS)
    _require(sorted(result.units) == units, "Replay units differ from audited units")
    _require(result.expected_hash.hex() == _sha(patched), "Replay MAIN SHA-256 mismatch")
    stacked = bool(meta["stack_source"] or third)
    skipped = [name for name, enabled in (("ui", ui), ("ba2", ba2), ("af_hooks", af)) if not enabled]
    default_icons = (all(rec["sha256"] == spec["default_sha256"]
                         for rec, spec in zip(meta["icons"], LAYERS["ui_icons"]["icons"], strict=True))
                     if ui else None)
    model_sha = (meta.get("model_754") or {}).get("sha256")
    is_v33c_or_synth = (model_sha is None or model_sha == "7902ba5c8c3f51dd08548dff9c4c7153c0921c0b176ab46850b01f5c79f9745f")
    defaults = ui and ba2 and default_icons and af == profile.startswith("z8-full")
    checked = not stacked and is_v33c_or_synth and (profile == "z8-model-only" or defaults)
    hashes = result.expected_hash.hex(), _sha(plugin.read_bytes())
    if checked:
        _require(hashes == RELEASE_DIGESTS[profile], f"{profile} offline SHA-256 mismatch: {hashes}")
    summary = dict(
        plugin=out_path.name, plugin_bytes=plugin.stat().st_size, plugin_sha256=hashes[1],
        patch_manifest_schema=PATCH_MANIFEST["schema_version"], profile=profile, target_model="Z8",
        target_firmware="C 3.11 (0x0003000b)", eg_original_sha256=EG_STOCK_SHA256,
        eg_result_sha256=hashes[0], eg_base_sha256=_sha(base), default_icons=default_icons,
        changed_bytes=third + own - len(shared), third_party_changed_bytes=third, furrykon_changed_bytes=own,
        touched_unit_count=len(units), touched_phys_nor_units=units,
        third_party_touched_phys_nor_units=sorted(tp_units), furrykon_touched_phys_nor_units=sorted(fk_units),
        relocated_caves=meta.get("relocated_caves", {}), bss_allocation=meta.get("bss_allocation"),
        stacked=stacked, skipped_modules=skipped, stack_source=meta["stack_source"],
        stack_input_name=meta["stack_input_name"], stack_input_sha256=meta["stack_input_sha256"],
        offline_replay_verified=True, offline_regression_verified=checked,
        matches_live_verified_golden_eg=False, matches_live_verified_golden_plugin=False, details=meta,
    )
    report_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return summary


def build_zplugin(*, stock, base, provenance, model_path, rank_table_path, out_path, batch,
                  profile="z8-full", icons_dir=DEFAULT_ICONS_DIR, no_ui=False, no_ba2=False, no_af_hooks=False):
    ui, ba2, af = check_options(profile, no_ui, no_ba2, no_af_hooks)
    _require(_sha(stock) == EG_STOCK_SHA256, "Expected verified Z8 C 3.11 stock MAIN")
    _guard_boot(base, provenance.get("stack_source") or "stack-base")
    guard_targets(base, ui=ui, ba2=ba2)
    buf = bytearray(base)
    meta = {key: provenance[key] for key in ("stack_source", "stack_input_name", "stack_input_sha256")}
    if af:
        meta.update(apply_af(buf, *plan_af(stock, base)))
    filename = rank_filename(profile, no_ba2)
    specs = json.loads(CURVES.read_text(encoding="utf-8"))["profiles"]
    ranks = {s["filename"]: s for s in specs}
    allowed_models = {
        LAYERS["model_754"]["result_sha256"],
        "9afc22010f38479a7047e20897c7a99246b07a046d95c3a13642b30a01de882e",
    }
    for key, path, allowed in (
        ("model_754", model_path, allowed_models),
        ("rank_table_754", rank_table_path, {ranks[filename]["expected_sha256"]}),
    ):
        data = path.read_bytes()
        actual_sha = _sha(data)
        _require(len(data) == LAYERS[key]["size"] and actual_sha in allowed, f"{profile} {key} mismatch")
        buf[_span(LAYERS[key])] = data
        meta[key] = dict(sha256=actual_sha, units=LAYERS[key]["units"])
    meta["rank_table_754"].update(filename=filename, gates=ranks[filename]["gates"])
    if ba2:
        meta["stage2b1_ba2_top32"] = apply_stage2b1_ba2_top32(buf)
    if ui:
        apply_strings(buf)
        meta["icons"] = apply_icons(buf, icons_dir)
        apply_menus(buf)
        meta["ui_strings"] = {k: LAYERS["ui_strings"][k] for k in ("languages", "sid")}
        for key in ("ui_menus", "ui_imenu"):
            meta[key] = dict(order=LAYERS[key]["order"], units=LAYERS[key]["units"])
    return audit_and_pack(stock, base, bytes(buf), out_path, batch, profile, meta, ui=ui, ba2=ba2)


def add_arguments(parser: argparse.ArgumentParser):
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--p0", type=Path, action=StoreOnce, help="128 MiB P0 (only MAIN is verified)")
    source.add_argument("--eg", type=Path, action=StoreOnce, help="Stock Z8 C 3.11 MAIN, optional 2 B trailer")
    parser.add_argument("--profile", action=StoreOnce, choices=RELEASE_DIGESTS, help="Default z8-full")
    stack = parser.add_mutually_exclusive_group()
    stack.add_argument("--stack-zplugin", type=Path, action=StoreOnce, help="Stock-based Z8 v6 nor-eg plugin")
    stack.add_argument("--base-eg", type=Path, action=StoreOnce, help="Third-party MAIN, optional 2 B trailer")
    parser.add_argument("--no-af-hooks", action=StoreTrueOnce, default=False, help="Skip all ARM AF hooks and BSS allocation")
    parser.add_argument("--no-ui", action=StoreTrueOnce, default=False, help="Skip UI edits")
    parser.add_argument("--no-ba2", action=StoreTrueOnce, default=False, help="Skip Top-32 and use stock-safe rank gates")
    parser.add_argument("--icons-dir", type=Path, action=StoreOnce, default=None,
                        help=f"Directory with 4 grayscale PNG icons (default: {DEFAULT_ICONS_DIR})")
    parser.add_argument("--out-dir", type=Path, action=StoreOnce, default=None,
                        help="Output directory when --out is omitted (default: build/z8)")
    parser.add_argument("--out", type=Path, action=StoreOnce, default=None, help="Explicit output .zplugin path")


if __name__ == "__main__":
    sys.path.insert(0, str(REPO_ROOT))
    import furrykon_cli

    furrykon_cli.main(["build-z8-plugin", *sys.argv[1:]])
