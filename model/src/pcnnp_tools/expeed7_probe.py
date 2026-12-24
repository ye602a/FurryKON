"""Offline EXPEED 7 NOR diagnostics. Only report metadata may be shared."""

from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import struct
import zlib

from .container import (
    ContainerError, STOCK_DESCRIPTOR_SIZE, STOCK_DESCRIPTOR_START, STOCK_MAGIC, parse_container,
)
from .outputs import basename


@dataclass(frozen=True)
class NorProfile:
    target_fw: str
    known_eg_len: int | None
    unit_size: int | None
    boot_code_len: int | None
    p0_size: int = 134_217_728
    eg_base: int = 0x160000
    eg_max_end: int = 0x05980000


# AnyZcam/ZFlashCore hardware profiles. All privacy boundaries are byte offsets,
# independent of the physical erase size. Lengths are hints, not version checks.
EXPEED7_NOR_PROFILES = {
    "z6iii": NorProfile("C 2.01", 88_830_365, 0x20000, boot_code_len=None),
    "z50ii": NorProfile("C 1.11", None, 0x10000, boot_code_len=None),
    "z5ii": NorProfile("C 1.20", 79_915_381, 0x10000, boot_code_len=0xE0000),
    "z8": NorProfile("C 3.11", 81_807_709, 0x10000, boot_code_len=None),
    # ZFlashCli GUIDE-DEV 7.1 lists 128 KiB and per-body DDR at 0x80000.
    # Leave erase geometry unverified here until independently confirmed.
    "z9": NorProfile("C 5.30+", 81_823_629, None, boot_code_len=None),
    "zf": NorProfile("C 3.01", 79_144_341, 0x10000, boot_code_len=None),
    "zr": NorProfile("C 1.10", 88_157_349, 0x20000, boot_code_len=None),
}


def _offsets(offset: int, base: int | None) -> dict:
    fields = {"eg_offset_hex": f"0x{offset:08X}"}
    if base is not None:
        fields["p0_offset_hex"] = f"0x{base + offset:08X}"
    return fields


def scan_containers(eg: bytes, base: int | None = None) -> list[dict]:
    from .assemble_release import STOCK_754_IMMUTABLE_SKELETON_SHA256, STOCK_754_SHA256
    from .parser import PayloadError, parse_payload

    results = []
    cursor = 0
    while (pos := eg.find(STOCK_MAGIC, cursor)) != -1:
        cursor = pos + len(STOCK_MAGIC)
        if pos + STOCK_DESCRIPTOR_START > len(eg):
            break
        # Reject inconsistent lengths before copying any candidate payload.
        header, payload, total = struct.unpack_from("<I4xI4xI", eg, pos + 0x18)
        inputs, outputs, stride = struct.unpack_from("<III", eg, pos + 0x40)
        if (inputs != 1 or not outputs or stride != STOCK_DESCRIPTOR_SIZE
                or header != STOCK_DESCRIPTOR_START + (inputs + outputs) * stride
                or total != ((header + payload + 15) & ~15) or pos + total > len(eg)
                or any(eg[pos + header + payload:pos + total])):
            continue
        raw = eg[pos:pos + total]
        try:
            model = parse_container(raw)
        except ContainerError:
            continue
        cursor = pos + total
        digest = sha256(raw).hexdigest()
        exact = digest == STOCK_754_SHA256
        skeleton = None
        count = None
        try:
            parsed = parse_payload(model.payload)
        except PayloadError:
            # Keep structurally valid containers even on an unknown IPU dialect.
            pass
        else:
            count = len(parsed.commands)
            masked = bytearray(model.payload)
            for span in parsed.mutable_spans:
                masked[span.start:span.end] = bytes(span.end - span.start)
            skeleton = sha256(masked).hexdigest()
        match = count == 5681 and skeleton == STOCK_754_IMMUTABLE_SKELETON_SHA256
        results.append({
            **_offsets(pos, base), "total_bytes": total, "header_size": header,
            "payload_bytes": payload, "sha256": digest, "exact_stock_754_match": exact,
            "command_count": count, "immutable_skeleton_sha256": skeleton,
            "skeleton_match": match, "compatible_with_v33c_weights": exact or match,
        })
    return results


def scan_rank_tables(eg: bytes, base: int | None = None) -> list[dict]:
    import numpy as np
    from .assemble_release import RANK_GATES_OFF, RANK_SIZE, STOCK_RANK_754_Z5II_C120_SHA256

    # Both known gate triples (including the pinned stock table) end in 0.80.
    marker = struct.pack("<f", 0.80)
    cursor = RANK_GATES_OFF + 8
    results = []
    while (hit := eg.find(marker, cursor)) != -1:
        cursor = hit + 4
        pos = hit - RANK_GATES_OFF - 8
        if pos + RANK_SIZE > len(eg):
            break
        if pos % 4:
            continue
        gates = struct.unpack_from("<3f", eg, pos + RANK_GATES_OFF)
        if not all(0 < gate <= 1 for gate in gates):
            continue
        curves = np.frombuffer(eg, "<f4", 12_000, pos + 24).reshape(12, 1000)
        if not (np.isfinite(curves).all() and curves.min() >= 0 and curves.max() <= 1
                and (curves[:, 1:] >= curves[:, :-1]).all()):
            continue
        digest = sha256(memoryview(eg)[pos:pos + RANK_SIZE]).hexdigest()
        results.append({
            **_offsets(pos, base), "sha256": digest, "gates": list(gates),
            "exact_z5ii_754_rank_match": digest == STOCK_RANK_754_Z5II_C120_SHA256,
        })
    return results


def _read_p0(path: Path, profile: NorProfile) -> bytes:
    with path.open("rb") as source:
        data = source.read(profile.p0_size + 1)
    if len(data) != profile.p0_size:
        raise ValueError("Each P0 must be exactly 134,217,728 bytes (128 MiB)")
    return data


def _slice_p0(raw: bytes, profile: NorProfile, report: dict) -> bytes:
    window = raw[profile.eg_base:profile.eg_max_end]
    data = window.rstrip(b"\xff")
    if not data:
        raise ValueError("EG window is entirely erased")
    trimmed = len(data)
    known = profile.known_eg_len
    use_known = known is not None and trimmed <= known
    if use_known and trimmed < known:
        data = window[:known]
    if not (0x160000 <= profile.eg_base < profile.eg_base + len(data) <= profile.eg_max_end <= 0x05980000):
        raise ValueError("Unsafe EG bounds")
    # Only publish a CRC for a verified code-only prefix. Never infer this
    # boundary from erase geometry or from another camera's boot layout.
    if profile.boot_code_len is not None:
        report["bootloader_code_crc32"] = f"{zlib.crc32(raw[:profile.boot_code_len]):08x}"
    report.update(
        trimmed_non_ff_len=trimmed,
        eg_len_source="known_profile" if use_known else "trimmed_ff_span",
    )
    return data


def probe(model: str, *, p0: Path | None = None, p0_second: Path | None = None,
          eg: Path | None = None) -> tuple[dict, bytes, str | None]:
    """Return the public report, private EG and local-only full boot CRC separately."""
    if (p0 is None) == (eg is None) or (p0_second is not None and p0 is None):
        raise ValueError("Use --p0 [--p0-second] or --eg")
    profile = EXPEED7_NOR_PROFILES[model]
    report = {
        "model": model, "target_fw": profile.target_fw, "unit_size": profile.unit_size,
        "nor_unit_size_bytes": profile.unit_size, "bootloader_code_crc32": None,
        "known_eg_len": profile.known_eg_len, "input_kind": "p0" if p0 else "eg",
        "input_basename": basename((p0 or eg).name), "dual_read_identical": None,
        "trailer_stripped": False, "privacy_scrubbed": True,
        "contains_vendor_bytes": False, "contains_serial_or_calibration": False,
    }
    full_crc = None
    base = None
    if p0 is not None:
        if p0_second is not None and os.path.samefile(p0, p0_second):
            raise ValueError("P0 reads refer to the same file")
        raw = _read_p0(p0, profile)
        if p0_second is not None:
            if raw != _read_p0(p0_second, profile):
                raise ValueError("P0 dual-read mismatch")
            report["dual_read_identical"] = True
        base = profile.eg_base
        full_crc = f"{zlib.crc32(raw[:base]):08x}"
        data = _slice_p0(raw, profile, report)
        del raw
    else:
        capacity = profile.eg_max_end - profile.eg_base
        with eg.open("rb") as source:
            data = source.read(capacity + 3)
        if not 1_048_576 <= len(data) <= capacity + 2:
            raise ValueError("Standalone EG must be 1 MiB to one EG window plus two bytes")
        if profile.known_eg_len and len(data) == profile.known_eg_len + 2:
            data = data[:-2]
            report["trailer_stripped"] = True
        report["eg_len_source"] = "standalone"
    # A standalone file may carry up to two unverified extra bytes. Never
    # consider them part of an extractable model or rank table.
    scan_data = data[:profile.eg_max_end - profile.eg_base]
    report.update(
        eg_len=len(data), eg_sha256=sha256(data).hexdigest(),
        pcnnp_containers=scan_containers(scan_data, base), rank_tables=scan_rank_tables(scan_data, base),
    )
    return report, data, full_crc
