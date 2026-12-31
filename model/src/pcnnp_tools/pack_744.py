# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Clean-room EXPEED 7 PCNNP 744 (Birds slot) zero-hook model packager & RFC v0.2 exporter.

Zero Nikon firmware bytes are stored in this repository.
- `npz_to_weights_f16_744`: zero-firmware 1,509,440 B physical FP16 stream (`pcnnp744-v1`).
- `export_744_subject_pack`: zero-firmware RFC v0.2 `variants/pcnnp744-v1` pack (and optional `S01.ZSP`).
- `build_744_z8m1`: assembles a 1,543,790 B `Z8M1` v1 (`slot=0, hdr=0xB0, tag=4`) binary locally from
  a user-supplied stock `PCNNP 744` container or EXPEED 7 firmware image containing the verified
  stock `PCNNP 744` blob (SHA-256 `c5b564ff...93f72`), with zero immutable graph-byte diffs.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import struct
import zlib

import numpy as np

from .container import STOCK_MAGIC, Z8M1Metadata, pack_container, parse_container
from .parser import parse_payload, repack_weights
from .subject_pack import (
    NATIVE_ICON_MAP,
    SUBJECT_ID,
    SUBJECT_ID_KEY,
    SUBJECT_NAMES,
    make_mono_wolf_bitmap_32x32,
    mono_bitmap_to_png_32x32,
)

STOCK_744_LEN = 1_543_904
STOCK_744_HEADER_SIZE = 0xB0
STOCK_744_PAYLOAD_LEN = 1_543_726
STOCK_744_SHA256 = "c5b564ff0c08f876b717649cacdd22ae5e997e0b1239fd99f9e7300531193f72"
ACTIVE_GROUPS_744 = 114
TOTAL_BLOCKS_744 = 2941
PHYSICAL_BYTES_744 = 1_509_440
ZSP2_HEADER_BYTES = 256
ZSP2_TOTAL_BYTES_744 = ZSP2_HEADER_BYTES + PHYSICAL_BYTES_744
Z8M1_TOTAL_BYTES_744 = 64 + STOCK_744_PAYLOAD_LEN

FOCUS_DEFAULTS_744 = {
    "scene": "wildlife",
    "style": "standard",
    "sticky": True,
    "coast": True,
    "stabilize": True,
    "depth": True,
}


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check_fp16_clean(arr: np.ndarray, key: str) -> None:
    bits = arr.view(np.uint16)
    exp = (bits >> 10) & 0x1F
    man = bits & 0x3FF
    _require(int(np.count_nonzero(exp == 31)) == 0, f"{key}: NaN/Inf FP16 forbidden")
    _require(int(np.count_nonzero((exp == 0) & (man != 0))) == 0, f"{key}: non-zero subnormal FP16 forbidden")


def load_clean_744_npz(npz_path: pathlib.Path) -> dict[str, np.ndarray]:
    """Load and validate a clean-room 114-group PCNNP 744 FP16 .npz archive."""
    out: dict[str, np.ndarray] = {}
    with np.load(npz_path, allow_pickle=False) as z:
        for g in range(ACTIVE_GROUPS_744):
            wk = f"group_{g:03d}.weights"
            bk = f"group_{g:03d}.bias"
            _require(wk in z and bk in z, f"missing {wk} or {bk} in {npz_path.name}")
            w = np.asarray(z[wk], dtype="<f2")
            b = np.asarray(z[bk], dtype="<f2")
            _require(w.ndim == 3 and b.ndim == 1, f"bad ndim in group_{g:03d}")
            nb, ol, il = w.shape
            _require(1 <= ol <= 16 and 1 <= il <= 16 and b.shape == (ol,), f"bad shape in group_{g:03d}")
            _check_fp16_clean(w, wk)
            _check_fp16_clean(b, bk)
            out[wk] = w
            out[bk] = b
    return out


def npz_to_weights_f16_744(npz_path: pathlib.Path) -> bytes:
    """Repack clean-room pcnnp744-v1 FP16 .npz into 1,509,440 B physical WEIGHTS.F16 stream."""
    weights = load_clean_744_npz(npz_path)
    out = bytearray()
    total_blocks = 0
    for g in range(ACTIVE_GROUPS_744):
        w = weights[f"group_{g:03d}.weights"]
        b = weights[f"group_{g:03d}.bias"]
        nb, ol, il = w.shape
        for idx in range(nb):
            mat = np.zeros((16, 16), dtype="<f2")
            mat[:ol, :il] = w[idx]
            out.extend(mat.tobytes())
            if idx == 0:
                bv = np.zeros((16,), dtype="<f2")
                bv[:ol] = b
                out.extend(bv.tobytes())
            total_blocks += 1
    _require(total_blocks == TOTAL_BLOCKS_744, f"expected {TOTAL_BLOCKS_744} IPU blocks, got {total_blocks}")
    _require(len(out) == PHYSICAL_BYTES_744, f"expected {PHYSICAL_BYTES_744} B WEIGHTS.F16, got {len(out)}")
    return bytes(out)


def find_stock_pcnnp744(source_bytes: bytes) -> bytes:
    """Locate the verified 1,543,904 B stock PCNNP 744 container inside any user-supplied file.

    Accepts a standalone `pcnnp_744_birds.bin` or a larger firmware dump (e.g., Z5II P0/EG or Z8 MAIN)
    without hardcoding body-specific offsets.
    """
    if len(source_bytes) == STOCK_744_LEN and _sha256(source_bytes) == STOCK_744_SHA256:
        return source_bytes

    pos = 0
    while True:
        idx = source_bytes.find(STOCK_MAGIC, pos)
        if idx < 0:
            break
        if idx + STOCK_744_LEN <= len(source_bytes):
            cand = source_bytes[idx : idx + STOCK_744_LEN]
            if _sha256(cand) == STOCK_744_SHA256:
                return cand
        pos = idx + 8

    raise ValueError(
        f"Verified stock PCNNP 744 ({STOCK_744_LEN:,} B, SHA-256 {STOCK_744_SHA256}) not found in supplied file. "
        "Provide an uncompressed stock pcnnp_744_birds.bin or plaintext EXPEED 7 firmware dump (e.g., Z5II C 1.20 P0/EG or Z8 C 3.11 MAIN)."
    )


def build_744_z8m1(
    *,
    npz_path: pathlib.Path,
    stock_source: pathlib.Path,
    out_path: pathlib.Path,
) -> dict:
    """Assemble a verified 1,543,790 B Z8M1 v1 (slot=0, hdr=0xB0, tag=4) PCNNP 744 binary locally."""
    stock_bytes = find_stock_pcnnp744(stock_source.read_bytes())
    c_stock = parse_container(stock_bytes)
    _require(
        c_stock.kind == "PCNNP"
        and len(c_stock.header) == STOCK_744_HEADER_SIZE
        and len(c_stock.payload) == STOCK_744_PAYLOAD_LEN,
        "unexpected stock PCNNP 744 container geometry",
    )
    parsed = parse_payload(c_stock.payload)
    _require(len(parsed.groups) == ACTIVE_GROUPS_744, f"expected {ACTIVE_GROUPS_744} groups in stock 744")

    weights = load_clean_744_npz(npz_path)
    rebuilt_payload = repack_weights(parsed, weights)
    _require(len(rebuilt_payload) == STOCK_744_PAYLOAD_LEN, "repacked payload size mismatch")

    # Verify zero immutable graph-byte modifications outside mutable spans.
    mask = bytearray(STOCK_744_PAYLOAD_LEN)
    for sp in parsed.mutable_spans:
        mask[sp.start : sp.end] = b"\x01" * (sp.end - sp.start)
    imm_diffs = sum(
        1 for i in range(STOCK_744_PAYLOAD_LEN) if not mask[i] and rebuilt_payload[i] != c_stock.payload[i]
    )
    _require(imm_diffs == 0, f"immutable graph bytes modified: {imm_diffs}")

    z8m1_bytes = pack_container(
        rebuilt_payload,
        Z8M1Metadata(slot=0, stock_header_size=STOCK_744_HEADER_SIZE, tag=4, version=1),
    )
    _require(len(z8m1_bytes) == Z8M1_TOTAL_BYTES_744, "unexpected Z8M1 total length")

    # Round-trip container verification before writing.
    parsed_out = parse_container(z8m1_bytes)
    _require(parsed_out.kind == "Z8M1" and parsed_out.payload == rebuilt_payload, "Z8M1 round-trip mismatch")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(z8m1_bytes)
    return {
        "format": "Z8M1",
        "template": "pcnnp744-v1",
        "slot": 0,
        "stock_header_size": STOCK_744_HEADER_SIZE,
        "tag": 4,
        "immutable_diffs": imm_diffs,
        "out_file": str(out_path),
        "out_bytes": len(z8m1_bytes),
        "out_sha256": _sha256(z8m1_bytes),
        "payload_crc32": f"{zlib.crc32(rebuilt_payload) & 0xFFFFFFFF:08x}",
        "weights_npz_sha256": _sha256(npz_path.read_bytes()),
    }


def _encode_utf16le_slot(text: str) -> bytes:
    raw = text.encode("utf-16le")
    _require(len(raw) <= 22, f"ZSP2 label exceeds 11 UTF-16LE code units: {text!r}")
    return raw + bytes(24 - len(raw))


def pack_zsp2_v2_744(
    weights_f16: bytes,
    *,
    subject_id: str = SUBJECT_ID,
    names: dict[str, str] | None = None,
    mono_bitmap: bytes | None = None,
) -> bytes:
    """Assemble a zero-firmware 1,509,696 B RFC v0.2 ZSP2 v2 package for pcnnp744-v1."""
    _require(len(weights_f16) == PHYSICAL_BYTES_744, f"expected {PHYSICAL_BYTES_744} B weights_f16")
    id_key = zlib.crc32(subject_id.encode("ascii")) & 0xFFFFFFFF
    param_crc = zlib.crc32(weights_f16) & 0xFFFFFFFF
    labels = names or SUBJECT_NAMES
    bmp = mono_bitmap if mono_bitmap is not None else make_mono_wolf_bitmap_32x32()
    _require(len(bmp) == 128, "expected 128 B 32x32 bitmap")

    header = bytearray(ZSP2_HEADER_BYTES)
    struct.pack_into(
        "<4sHHIII4BI",
        header,
        0,
        b"ZSP2",
        2,
        744,
        len(weights_f16),
        param_crc,
        id_key,
        0,     # scene = wildlife
        0,     # style = standard
        0x0F,  # sticky | coast | stabilize | depth
        0,
        0,     # parts_mask = 0 (native 744 layout)
    )
    for idx, lang in enumerate(("en", "zh-CN", "zh-TW", "ja")):
        header[28 + idx * 24 : 28 + (idx + 1) * 24] = _encode_utf16le_slot(labels[lang])
    header[124:252] = bmp
    struct.pack_into("<I", header, 252, zlib.crc32(header[:252]) & 0xFFFFFFFF)
    out = bytes(header) + weights_f16
    _require(len(out) == ZSP2_TOTAL_BYTES_744, "unexpected ZSP2 744 total length")
    return out


def _write_lf_json(path: pathlib.Path, obj: dict) -> bytes:
    data = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    path.write_bytes(data)
    return data


def export_744_subject_pack(
    *,
    out_dir: pathlib.Path,
    npz_path: pathlib.Path,
    icons_dir: pathlib.Path,
    revision: str,
    source_commit: str,
    emit_zsp2: bool = False,
) -> dict:
    """Export a zero-firmware RFC v0.2 pcnnp744-v1 variant directory (hook-free Basic tier)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    native_dir = out_dir / "icons" / "native"
    native_dir.mkdir(parents=True, exist_ok=True)

    weights_f16 = npz_to_weights_f16_744(npz_path)
    (out_dir / "WEIGHTS.F16").write_bytes(weights_f16)

    mono_bmp = make_mono_wolf_bitmap_32x32()
    icon_png = mono_bitmap_to_png_32x32(mono_bmp)
    (out_dir / "ICON.PNG").write_bytes(icon_png)

    native_hashes: dict[str, str] = {}
    for dst_name, src_name, _ in NATIVE_ICON_MAP:
        src = icons_dir / src_name
        _require(src.is_file(), f"missing native icon {src}")
        raw = src.read_bytes()
        (native_dir / dst_name).write_bytes(raw)
        native_hashes[dst_name] = _sha256(raw)

    subject_doc = {
        "schema": 2,
        "id": SUBJECT_ID,
        "template": "pcnnp744-v1",
        "name": dict(SUBJECT_NAMES),
        "minimum_capabilities": [],
        "enhanced_capabilities": ["hud_icon"],
    }
    subject_bytes = _write_lf_json(out_dir / "SUBJECT.JSON", subject_doc)
    focus_bytes = _write_lf_json(out_dir / "FOCUS.JSON", dict(FOCUS_DEFAULTS_744))

    base_url = f"https://github.com/ye602a/FurryKON/blob/{source_commit}"
    exc_url = f"{base_url}/EXCEPTIONS.md"
    source_doc = {
        "schema": 2,
        "revision": revision,
        "weights": {
            "author": "ye602a (FurryKON)",
            "source": f"{base_url}/model/weights/{npz_path.name}",
            "commit": source_commit,
            "license": "CC-BY-NC-SA-4.0",
            "additional_permission": exc_url,
            "changes": "Experimental zero-hook pcnnp744-v1 physical stream (1,509,440 B; 0 subnormals; offline-only)",
            "npz_sha256": _sha256(npz_path.read_bytes()),
            "weights_sha256": _sha256(weights_f16),
            "weights_crc32": f"{zlib.crc32(weights_f16) & 0xFFFFFFFF:08x}",
        },
        "config": {
            "author": "ye602a (FurryKON)",
            "source": f"https://github.com/ye602a/FurryKON/tree/{source_commit}",
            "commit": source_commit,
            "license": "CC-BY-NC-SA-4.0",
            "additional_permission": exc_url,
            "changes": "pcnnp744-v1 wildlife layout metadata (zero required firmware hooks)",
            "subject_json_sha256": _sha256(subject_bytes),
            "focus_json_sha256": _sha256(focus_bytes),
        },
        "icon": {
            "author": "ye602a (FurryKON)",
            "source": f"https://github.com/ye602a/FurryKON/tree/{source_commit}/z5ii/assets/icons",
            "commit": source_commit,
            "license": "CC-BY-NC-SA-4.0",
            "additional_permission": exc_url,
            "changes": "Shared FurryKON 32x32 mono and native RGBA icon assets",
            "zsp2_mono_32x32_bitmap_sha256": _sha256(mono_bmp),
            "icon_png_sha256": _sha256(icon_png),
            "native_png_sha256": native_hashes,
        },
    }
    _write_lf_json(out_dir / "SOURCE.JSON", source_doc)

    summary = {
        "subject_id": SUBJECT_ID,
        "template": "pcnnp744-v1",
        "id_key": f"0x{SUBJECT_ID_KEY:08x}",
        "revision": revision,
        "weights_f16_bytes": len(weights_f16),
        "weights_f16_sha256": source_doc["weights"]["weights_sha256"],
        "weights_f16_crc32": source_doc["weights"]["weights_crc32"],
        "out_dir": str(out_dir),
    }

    if emit_zsp2:
        zsp2 = pack_zsp2_v2_744(weights_f16, mono_bitmap=mono_bmp)
        (out_dir / "S01.ZSP").write_bytes(zsp2)
        summary["s01_zsp_bytes"] = len(zsp2)
        summary["s01_zsp_sha256"] = _sha256(zsp2)

    return summary
