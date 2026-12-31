# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Clean-room EXPEED 7 Subject Package RFC v0.2 exporter (zero vendor bytes).

Converts clean-room FurryKON FP16 .npz weights directly into the 1,506,336 B
pcnnp754-v1 physical stream (WEIGHTS.F16) and optional 1,506,592 B ZSP2 v2
package without requiring any Nikon firmware dump.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import struct
import zlib

import numpy as np

SUBJECT_ID = "ye602a.furrykon"
SUBJECT_ID_KEY = zlib.crc32(SUBJECT_ID.encode("ascii")) & 0xFFFFFFFF
PARTS_MASK = 0x000280D0  # body<-body_alt, head<-head, eye_left<-eye_left
PHYSICAL_BYTES = 1_506_336
ACTIVE_GROUPS = 113
ZSP2_HEADER_BYTES = 256
ZSP2_TOTAL_BYTES = ZSP2_HEADER_BYTES + PHYSICAL_BYTES

SUBJECT_NAMES = {
    "en": "FurryKON",
    "zh-CN": "兽装",
    "zh-TW": "獸裝",
    "ja": "ケモノ",
}

FOCUS_DEFAULTS = {
    "scene": "vehicle",
    "style": "standard",
    "sticky": True,
    "coast": True,
    "stabilize": True,
    "depth": True,
}

NATIVE_ICON_MAP = (
    ("menu_72x36.png", "paw_1693_72x36.png", (72, 36)),
    ("imenu_64x32.png", "paw_16a1_64x32.png", (64, 32)),
    ("hud_fill_24x32.png", "paw_169f_24x32.png", (24, 32)),
    ("hud_outline_28x36.png", "paw_16a0_28x36.png", (28, 36)),
)


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check_fp16_clean_array(arr: np.ndarray, key: str) -> None:
    bits = arr.view(np.uint16)
    exp = (bits >> 10) & 0x1F
    man = bits & 0x3FF
    _require(int(np.count_nonzero(exp == 31)) == 0, f"{key}: NaN/Inf FP16 forbidden")
    _require(int(np.count_nonzero((exp == 0) & (man != 0))) == 0, f"{key}: non-zero subnormal FP16 forbidden")


def npz_to_weights_f16(npz_path: pathlib.Path) -> bytes:
    """Repack clean-room pcnnp754-v1 FP16 .npz into 1,506,336 B physical stream.

    Unused lanes in 16x16 matrix blocks and 16-element bias vectors are strictly
    zero-padded (77,592 B total), matching RFC v0.2 pcnnp754-v1 verification.
    """
    with np.load(npz_path, allow_pickle=False) as z:
        out = bytearray()
        total_blocks = 0
        for g in range(ACTIVE_GROUPS):
            wk = f"group_{g:03d}.weights"
            bk = f"group_{g:03d}.bias"
            _require(wk in z and bk in z, f"missing {wk} or {bk} in {npz_path.name}")
            w = np.asarray(z[wk], dtype="<f2")
            b = np.asarray(z[bk], dtype="<f2")
            _require(w.ndim == 3 and b.ndim == 1, f"bad ndim in group_{g:03d}")
            nb, ol, il = w.shape
            _require(1 <= ol <= 16 and 1 <= il <= 16 and b.shape == (ol,), f"bad shape in group_{g:03d}")
            _check_fp16_clean_array(w, wk)
            _check_fp16_clean_array(b, bk)
            for idx in range(nb):
                mat = np.zeros((16, 16), dtype="<f2")
                mat[:ol, :il] = w[idx]
                out.extend(mat.tobytes())
                if idx == 0:
                    bv = np.zeros((16,), dtype="<f2")
                    bv[:ol] = b
                    out.extend(bv.tobytes())
                total_blocks += 1
    _require(total_blocks == 2935, f"expected 2935 IPU blocks, got {total_blocks}")
    _require(len(out) == PHYSICAL_BYTES, f"expected {PHYSICAL_BYTES} B WEIGHTS.F16, got {len(out)}")
    return bytes(out)


def make_mono_wolf_bitmap_32x32() -> bytes:
    """Return 128 B 32x32 1-bit MSB-first monochrome wolf silhouette."""
    bits = bytearray(128)
    for y in range(32):
        radius = max(0, 14 - max(0, y - 16))
        for x in range(32):
            d = abs(2 * x - 31)
            ear = y >= 2 and d <= 27 and d >= 29 - 2 * y
            face = y >= 10 and d < 2 * radius
            if (ear or face) and y < 30 and not (15 <= y <= 17 and 7 <= d <= 13):
                bits[4 * y + x // 8] |= 128 >> (x % 8)
    return bytes(bits)


def mono_bitmap_to_png_32x32(bitmap: bytes) -> bytes:
    """Encode a 128 B 32x32 1-bit MSB-first bitmap as a canonical 1-bit PNG."""
    _require(len(bitmap) == 128, "expected 128 B 32x32 1-bit bitmap")

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I4s", len(payload), tag) + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 32, 32, 1, 0, 0, 0, 0)
    scanlines = b"".join(b"\x00" + bitmap[row * 4 : (row + 1) * 4] for row in range(32))
    idat = zlib.compress(scanlines, level=9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _encode_utf16le_slot(text: str) -> bytes:
    raw = text.encode("utf-16le")
    _require(len(raw) <= 22, f"ZSP2 label exceeds 11 UTF-16LE code units: {text!r}")
    return raw + bytes(24 - len(raw))


def pack_zsp2_v2(
    weights_f16: bytes,
    *,
    subject_id: str = SUBJECT_ID,
    names: dict[str, str] | None = None,
    parts_mask: int = PARTS_MASK,
    scene: int = 3,
    style: int = 0,
    options: int = 0x0F,
    mono_bitmap: bytes | None = None,
) -> bytes:
    """Assemble a 1,506,592 B RFC v0.2 ZSP2 v2 package (zero vendor bytes)."""
    _require(len(weights_f16) == PHYSICAL_BYTES, f"expected {PHYSICAL_BYTES} B weights_f16")
    _require(0 <= scene <= 3 and 0 <= style <= 3 and 0 <= options <= 15, "invalid focus policy fields")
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
        754,
        len(weights_f16),
        param_crc,
        id_key,
        scene,
        style,
        options,
        0,
        parts_mask,
    )
    for idx, lang in enumerate(("en", "zh-CN", "zh-TW", "ja")):
        header[28 + idx * 24 : 28 + (idx + 1) * 24] = _encode_utf16le_slot(labels[lang])
    header[124:252] = bmp
    struct.pack_into("<I", header, 252, zlib.crc32(header[:252]) & 0xFFFFFFFF)
    out = bytes(header) + weights_f16
    _require(len(out) == ZSP2_TOTAL_BYTES, "unexpected ZSP2 total length")
    return out


def _write_lf_json(path: pathlib.Path, obj: dict) -> bytes:
    data = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    path.write_bytes(data)
    return data


def export_subject_pack(
    *,
    out_dir: pathlib.Path,
    npz_path: pathlib.Path,
    curves_path: pathlib.Path,
    icons_dir: pathlib.Path,
    revision: str,
    source_commit: str,
    emit_zsp2: bool = False,
) -> dict:
    """Export a clean-room RFC v0.2 packs/ye602a.furrykon/ directory."""
    out_dir.mkdir(parents=True, exist_ok=True)
    native_dir = out_dir / "icons" / "native"
    native_dir.mkdir(parents=True, exist_ok=True)

    weights_f16 = npz_to_weights_f16(npz_path)
    (out_dir / "WEIGHTS.F16").write_bytes(weights_f16)

    rank_bytes = curves_path.read_bytes()
    _require(b"\r" not in rank_bytes, f"{curves_path.name} must use LF line endings")
    (out_dir / "RANK.JSON").write_bytes(rank_bytes)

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
        "template": "pcnnp754-v1",
        "name": dict(SUBJECT_NAMES),
        "parts": {
            "body": "body_alt",
            "head": "head",
            "eye_left": "eye_left",
        },
        "minimum_capabilities": [
            "bh02d",
            "min_eye_px_2",
            "rank_sidecar",
        ],
        "enhanced_capabilities": [
            "coproc_top32",
            "dynamic_roi",
            "hud_icon",
        ],
    }
    subject_bytes = _write_lf_json(out_dir / "SUBJECT.JSON", subject_doc)
    focus_bytes = _write_lf_json(out_dir / "FOCUS.JSON", dict(FOCUS_DEFAULTS))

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
            "changes": "Repacked in pcnnp754-v1 physical order (1,506,336 B; 77,592 B zero extra slots; 0 subnormals)",
            "npz_sha256": _sha256(npz_path.read_bytes()),
            "weights_sha256": _sha256(weights_f16),
            "weights_crc32": f"{zlib.crc32(weights_f16) & 0xFFFFFFFF:08x}",
        },
        "rank_curves": {
            "author": "ye602a (FurryKON)",
            "source": f"{base_url}/model/weights/{curves_path.name}",
            "commit": source_commit,
            "license": "CC-BY-NC-SA-4.0",
            "additional_permission": exc_url,
            "sha256": _sha256(rank_bytes),
            "note": "Clean-room declarative curve knots and 3 gates (0 vendor bytes)",
        },
        "config": {
            "author": "ye602a (FurryKON)",
            "source": f"https://github.com/ye602a/FurryKON/tree/{source_commit}",
            "commit": source_commit,
            "license": "CC-BY-NC-SA-4.0",
            "additional_permission": exc_url,
            "subject_json_sha256": _sha256(subject_bytes),
            "focus_json_sha256": _sha256(focus_bytes),
        },
        "icon": {
            "author": "ye602a (FurryKON)",
            "source": f"https://github.com/ye602a/FurryKON/tree/{source_commit}/z5ii/assets/icons",
            "commit": source_commit,
            "license": "CC-BY-NC-SA-4.0",
            "additional_permission": exc_url,
            "zsp2_mono_32x32_bitmap_sha256": _sha256(mono_bmp),
            "icon_png_sha256": _sha256(icon_png),
            "native_png_sha256": native_hashes,
        },
        "runtime_code": [
            {
                "strategy": "bh-02d",
                "author": "ye602a (FurryKON)",
                "source": f"https://github.com/ye602a/FurryKON/tree/{source_commit}/strategies/bh-02d",
                "license": "GPL-3.0-only OR CC-BY-NC-SA-4.0",
                "note": "Optional build-time trusted strategy C source and S1-S8 vectors; never packaged in ZSP2",
            }
        ],
    }
    _write_lf_json(out_dir / "SOURCE.JSON", source_doc)

    summary = {
        "subject_id": SUBJECT_ID,
        "id_key": f"0x{SUBJECT_ID_KEY:08x}",
        "revision": revision,
        "weights_f16_bytes": len(weights_f16),
        "weights_f16_sha256": source_doc["weights"]["weights_sha256"],
        "weights_f16_crc32": source_doc["weights"]["weights_crc32"],
        "rank_json_sha256": source_doc["rank_curves"]["sha256"],
        "out_dir": str(out_dir),
    }

    if emit_zsp2:
        zsp2 = pack_zsp2_v2(weights_f16, mono_bitmap=mono_bmp)
        (out_dir / "S01.ZSP").write_bytes(zsp2)
        summary["s01_zsp_bytes"] = len(zsp2)
        summary["s01_zsp_sha256"] = _sha256(zsp2)

    return summary
