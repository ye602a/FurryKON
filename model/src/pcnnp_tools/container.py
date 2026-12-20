"""Stock PCNNP and Fenestra Z8M1 v1 containers, independent of the IPU stream."""

from dataclasses import dataclass
import struct
import zlib


STOCK_MAGIC = b"PCNNP\0\0\0"
Z8M1_MAGIC = b"Z8M1"
Z8M1_HEADER_SIZE = 0x40
STOCK_DESCRIPTOR_START = 0x50
STOCK_DESCRIPTOR_SIZE = 0x20
_U32 = struct.Struct("<I")
_DESCRIPTOR = struct.Struct("<8I")
_Z8M1 = struct.Struct("<4s8I24sI")


class ContainerError(ValueError):
    """The file does not match a supported container or failed integrity checks."""


@dataclass(frozen=True)
class TensorDescriptor:
    width: int
    height: int
    channels: int
    row_bytes: int
    plane_bytes: int
    field_14: int
    field_18: int
    offset: int


@dataclass(frozen=True)
class StockMetadata:
    """Retain all raw words, including the ones whose meanings are unknown."""

    header: bytes
    input: TensorDescriptor
    outputs: tuple[TensorDescriptor, ...]

    @property
    def header_size(self) -> int:
        return len(self.header)


@dataclass(frozen=True)
class Z8M1Metadata:
    slot: int
    stock_header_size: int
    tag: int
    version: int = 1


@dataclass(frozen=True)
class ModelContainer:
    kind: str
    header: bytes
    payload: bytes
    padding: bytes
    metadata: StockMetadata | Z8M1Metadata


def _word(data: bytes, offset: int) -> int:
    return _U32.unpack_from(data, offset)[0]


def _align16(size: int) -> int:
    return (size + 15) & ~15


def _read_stock_metadata(header: bytes) -> StockMetadata:
    if len(header) < STOCK_DESCRIPTOR_START or not header.startswith(STOCK_MAGIC):
        raise ContainerError("invalid stock header")
    input_count = _word(header, 0x40)
    output_count = _word(header, 0x44)
    expected_size = STOCK_DESCRIPTOR_START + (input_count + output_count) * STOCK_DESCRIPTOR_SIZE
    if input_count != 1 or output_count < 1 or expected_size != len(header):
        raise ContainerError("stock descriptor counts do not match the header size")
    if _word(header, 0x18) != len(header) or _word(header, 0x48) != STOCK_DESCRIPTOR_SIZE:
        raise ContainerError("invalid stock header size or descriptor stride")
    descriptors = tuple(
        TensorDescriptor(*_DESCRIPTOR.unpack_from(header, offset))
        for offset in range(STOCK_DESCRIPTOR_START, len(header), STOCK_DESCRIPTOR_SIZE)
    )
    return StockMetadata(header, descriptors[0], descriptors[1:])


def parse_container(data: bytes) -> ModelContainer:
    """Split a supported file and verify its sizes, padding and any checksums."""
    data = bytes(data)
    if data.startswith(STOCK_MAGIC):
        if len(data) < STOCK_DESCRIPTOR_START:
            raise ContainerError("truncated stock header")
        header_size = _word(data, 0x18)
        metadata = _read_stock_metadata(data[:header_size])
        payload_end = header_size + _word(data, 0x20)
        if _word(data, 0x28) != len(data) or _align16(payload_end) != len(data):
            raise ContainerError("stock payload, alignment and file sizes disagree")
        padding = data[payload_end:]
        if any(padding):
            raise ContainerError("stock alignment padding must be zero")
        return ModelContainer("PCNNP", metadata.header, data[header_size:payload_end], padding, metadata)

    if data.startswith(Z8M1_MAGIC):
        if len(data) < Z8M1_HEADER_SIZE:
            raise ContainerError("truncated Z8M1 header")
        header = data[:Z8M1_HEADER_SIZE]
        _, version, slot, reserved_0c, size, payload_crc, reserved_18, stock_size, tag, reserved, header_crc = (
            _Z8M1.unpack(header)
        )
        if zlib.crc32(header[:0x3C]) != header_crc:
            raise ContainerError("Z8M1 header CRC32 mismatch")
        if version != 1 or reserved_0c or reserved_18 or any(reserved):
            raise ContainerError("unsupported Z8M1 version or reserved fields")
        payload = data[Z8M1_HEADER_SIZE:]
        if size != len(payload):
            raise ContainerError("Z8M1 payload size does not match the file")
        if zlib.crc32(payload) != payload_crc:
            raise ContainerError("Z8M1 payload CRC32 mismatch")
        return ModelContainer("Z8M1", header, payload, b"", Z8M1Metadata(slot, stock_size, tag, version))

    raise ContainerError("expected PCNNP or Z8M1 magic")


def build_z8m1_header(payload: bytes, metadata: Z8M1Metadata) -> bytes:
    """Rebuild both CRC-32/ISO-HDLC checksums from metadata and payload bytes."""
    if metadata.version != 1:
        raise ContainerError("only Z8M1 version 1 is supported")
    header = _Z8M1.pack(
        Z8M1_MAGIC, metadata.version, metadata.slot, 0, len(payload),
        zlib.crc32(payload), 0, metadata.stock_header_size, metadata.tag, bytes(24), 0,
    )
    return header[:0x3C] + _U32.pack(zlib.crc32(header[:0x3C]))


def pack_container(payload: bytes, metadata: StockMetadata | Z8M1Metadata) -> bytes:
    """Wrap a payload using the target format's metadata.

    For stock output, use the stock header from the intended slot as the
    template. Z8M1 omits the stock tensor descriptors needed to create it.
    """
    payload = bytes(payload)
    if isinstance(metadata, Z8M1Metadata):
        return build_z8m1_header(payload, metadata) + payload
    if not isinstance(metadata, StockMetadata):
        raise TypeError("expected StockMetadata or Z8M1Metadata")
    _read_stock_metadata(metadata.header)
    header = bytearray(metadata.header)
    total = len(header) + len(payload)
    aligned = _align16(total)
    _U32.pack_into(header, 0x20, len(payload))
    _U32.pack_into(header, 0x28, aligned)
    return bytes(header) + payload + bytes(aligned - total)
