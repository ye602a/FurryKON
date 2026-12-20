"""Walk the EXPEED 7 IPU stream as little-endian halfwords.

Names describe fields inferred from the five detector layouts. Raw selector
words are available to consumers that need to investigate hardware semantics.
"""

from bisect import bisect_left
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace

import numpy as np


_FP16 = np.dtype("<f2")
_LANES = 16
_WEIGHT_WORDS = _LANES * _LANES
_SHIFT_WORDS = {0x7000, 0x7001, 0x7004, 0x7010, 0x7011, 0x7014, 0x7040, 0x7041, 0x7044}
_TRANSFER_WORDS = {0x200C, 0x2200, 0x3000, 0x3100, 0x3200, 0x3300}
_SEPARATOR_PREFIX = (0x4400, 0xAAAA, 0xAAAA, 0, 0x3333, 0x3333)


class PayloadError(ValueError):
    """An unsupported or malformed IPU command stream."""


@dataclass(frozen=True)
class Command:
    offset: int
    kind: str
    words: tuple[int, ...]

    @property
    def end(self) -> int:
        return self.offset + 2 * len(self.words)

    @property
    def opcode(self) -> int:
        return self.words[0]

    @property
    def transfer_address(self) -> int | None:
        if self.kind == "transfer":
            return (self.words[1] << 16) | self.words[2]
        return None


@dataclass(frozen=True)
class ByteSpan:
    start: int
    end: int
    kind: str


@dataclass(frozen=True)
class CoefficientBlock:
    header_offset: int
    flags: int
    input_selector: int
    output_selector: int

    @property
    def weight_offset(self) -> int:
        return self.header_offset + 6

    @property
    def bias_offset(self) -> int | None:
        if self.flags & 0x0200:
            return self.weight_offset + 2 * _WEIGHT_WORDS
        return None


@dataclass(frozen=True)
class ChannelGroup:
    index: int
    blocks: tuple[CoefficientBlock, ...]
    geometry_words: tuple[int, int]
    input_lanes: int
    output_lanes: int = _LANES

    @property
    def name(self) -> str:
        return f"group_{self.index:03d}"

    @property
    def offset(self) -> int:
        return self.blocks[0].header_offset

    @property
    def output_selector(self) -> int:
        return self.blocks[0].output_selector

    @property
    def extent_words(self) -> tuple[int, int]:
        """Geometry operands as (width, height), with the width flag masked."""
        height, width = self.geometry_words
        return width & 0x0FFF, height & 0xFF


@dataclass(frozen=True)
class Layer:
    """One scheduled weight-bearing stage. The tiled stem repeats two stages."""

    index: int
    groups: tuple[ChannelGroup, ...]
    weight_shape: tuple[int, int, int, int] | None

    @property
    def offset(self) -> int:
        return self.groups[0].offset


@dataclass(frozen=True)
class ParsedModel:
    payload: bytes
    commands: tuple[Command, ...]
    layers: tuple[Layer, ...]
    groups: tuple[ChannelGroup, ...]
    mutable_spans: tuple[ByteSpan, ...]

    @property
    def immutable_spans(self) -> tuple[ByteSpan, ...]:
        spans = []
        end = 0
        for span in self.mutable_spans:
            if end < span.start:
                spans.append(ByteSpan(end, span.start, "immutable"))
            end = span.end
        if end < len(self.payload):
            spans.append(ByteSpan(end, len(self.payload), "immutable"))
        return tuple(spans)


def _command_type(opcode: int) -> tuple[str, int]:
    if (opcode & 0xF8FF) == 0xA000:
        return "coefficient", 3
    if opcode in _TRANSFER_WORDS:
        return "transfer", 6
    if (opcode & 0xFF00) == 0x4C00:
        return "geometry", 2
    if opcode in {0x68A0, 0x69A0, 0x6820}:
        return "remap", 3
    if opcode in _SHIFT_WORDS:
        return "phase", 1
    if opcode == 0x4400:
        return "separator", 8
    if opcode in {0x4080, 0x4480, 0x00FF}:
        return "control", 1
    if opcode == 0:
        return "end", 1
    raise PayloadError(f"unknown command 0x{opcode:04X}")


def _walk(payload: bytes) -> tuple[list[Command], list[ChannelGroup]]:
    words = np.frombuffer(payload, dtype="<u2").tolist()
    commands = []
    groups = []
    blocks = []
    geometry = None
    group_geometry = None
    rgb_transfer = False
    input_lanes = _LANES
    cursor = 0
    while cursor < len(words):
        opcode = words[cursor]
        try:
            kind, size = _command_type(opcode)
        except PayloadError as exc:
            raise PayloadError(f"payload 0x{2 * cursor:X}: {exc}") from exc
        operands = tuple(words[cursor:cursor + size])
        if len(operands) != size:
            raise PayloadError(f"truncated {kind} at 0x{2 * cursor:X}")
        command = Command(2 * cursor, kind, operands)
        commands.append(command)
        cursor += size

        if kind == "geometry":
            geometry = operands
        elif opcode == 0x200C:
            rgb_transfer = True
        elif kind == "separator":
            if operands[:6] != _SEPARATOR_PREFIX or operands[6:] not in {(0x3333, 0x3333), (0, 0)}:
                raise PayloadError(f"invalid separator at 0x{command.offset:X}")
        elif kind == "coefficient":
            block = CoefficientBlock(command.offset, *operands)
            if block.bias_offset is not None:
                if blocks:
                    groups.append(ChannelGroup(len(groups), tuple(blocks), group_geometry, input_lanes))
                blocks = []
                group_geometry = geometry
                input_lanes = 3 if rgb_transfer else _LANES
            if group_geometry is None:
                raise PayloadError(f"coefficient data before geometry and bias at 0x{command.offset:X}")
            if blocks and block.output_selector != blocks[0].output_selector:
                raise PayloadError(f"unexpected output selector at 0x{command.offset:X}")
            blocks.append(block)
            rgb_transfer = False
            cursor += _WEIGHT_WORDS + (_LANES if block.bias_offset is not None else 0)
            if cursor > len(words):
                raise PayloadError(f"truncated coefficient data at 0x{command.offset:X}")
        elif kind == "end":
            if cursor != len(words):
                raise PayloadError(f"unexpected terminator at 0x{command.offset:X}")

    if not blocks or commands[-1].kind != "end":
        raise PayloadError("incomplete IPU stream")
    groups.append(ChannelGroup(len(groups), tuple(blocks), group_geometry, input_lanes))
    return commands, groups


def _make_layer(index: int, groups: list[ChannelGroup], controls: list[Command]) -> Layer:
    transfers = Counter(command.opcode for command in controls if command.kind == "transfer")
    geometry_offsets = [command.offset for command in controls if command.kind == "geometry"]
    first = groups[0]
    block_count = len(first.blocks)
    export_channels = transfers[0x3000] + transfers[0x3100]
    if not export_channels and block_count == 3 and first.extent_words == (24, 16):
        # 700's intermediate 1x1 layer copies 24 planes on each of two routes.
        export_channels = transfers[0x3200] // 2
    if export_channels:
        used_last = export_channels - (len(groups) - 1) * _LANES
        if not 1 <= used_last <= _LANES:
            raise PayloadError(f"output transfers disagree with channel groups at 0x{first.offset:X}")
        groups[-1] = replace(groups[-1], output_lanes=used_last)

    weight_shape = None
    if all(len(group.blocks) == block_count and group.input_lanes == first.input_lanes for group in groups):
        # Each new spatial tap starts with a geometry command. Pointwise
        # stages reuse a single geometry across each output group's blocks.
        taps = {
            1 + bisect_left(geometry_offsets, group.blocks[-1].header_offset)
            - bisect_left(geometry_offsets, group.offset)
            for group in groups
        }
        kernel = {1: 1, 9: 3}.get(taps.pop()) if len(taps) == 1 else None
        if kernel is not None and block_count % (kernel * kernel) == 0:
            weight_shape = (
                sum(group.output_lanes for group in groups),
                first.input_lanes * (block_count // (kernel * kernel)),
                kernel,
                kernel,
            )
    return Layer(index, tuple(groups), weight_shape)


def _layers(commands: list[Command], groups: list[ChannelGroup], size: int) -> tuple[Layer, ...]:
    command_offsets = [command.offset for command in commands]
    boundaries = [i for i, group in enumerate(groups) if group.output_selector == 0]
    if not boundaries or boundaries[0] != 0:
        raise PayloadError("initial output selector is not zero")
    layers = []
    for start, stop in zip(boundaries, boundaries[1:] + [len(groups)]):
        first_command = bisect_left(command_offsets, groups[start].offset)
        end_offset = groups[stop].offset if stop < len(groups) else size
        end_command = bisect_left(command_offsets, end_offset)
        layers.append(_make_layer(len(layers), groups[start:stop], commands[first_command:end_command]))
    return tuple(layers)


def _mutable_spans(groups: tuple[ChannelGroup, ...]) -> tuple[ByteSpan, ...]:
    spans = []
    for group in groups:
        for block in group.blocks:
            start = block.weight_offset
            if group.input_lanes == _LANES:
                spans.append(ByteSpan(start, start + 2 * _LANES * group.output_lanes, "weight"))
            else:
                for row in range(group.output_lanes):
                    row_start = start + 2 * _LANES * row
                    spans.append(ByteSpan(row_start, row_start + 2 * group.input_lanes, "weight"))
            if block.bias_offset is not None:
                spans.append(ByteSpan(block.bias_offset, block.bias_offset + 2 * group.output_lanes, "bias"))
    return tuple(spans)


def parse_payload(payload_bytes: bytes) -> ParsedModel:
    """Parse commands, physical coefficient blocks and the observed schedule."""
    payload = bytes(payload_bytes)
    if len(payload) % 2 or not payload.startswith(b"\x80\x40\x00\x70\x80\x44"):
        raise PayloadError("expected a halfword-aligned IPU payload with the PCNNP preamble")
    commands, groups = _walk(payload)
    layers = _layers(commands, groups, len(payload))
    groups = tuple(group for layer in layers for group in layer.groups)
    return ParsedModel(payload, tuple(commands), layers, groups, _mutable_spans(groups))


def _matrix(payload: bytes | bytearray, block: CoefficientBlock) -> np.ndarray:
    return np.frombuffer(payload, _FP16, _WEIGHT_WORDS, block.weight_offset).reshape(_LANES, _LANES)


def unpack_weights(parsed: ParsedModel) -> dict[str, np.ndarray]:
    """Copy active FP16 lanes into arrays in stream order.

    A group's weight shape is (scheduled blocks, output lanes, input lanes).
    Repeated tiled stem groups are independent entries in this physical view.
    """
    weights = {}
    for group in parsed.groups:
        weights[f"{group.name}.weights"] = np.stack([
            _matrix(parsed.payload, block)[:group.output_lanes, :group.input_lanes]
            for block in group.blocks
        ])
        weights[f"{group.name}.bias"] = np.frombuffer(
            parsed.payload, _FP16, group.output_lanes, group.blocks[0].bias_offset,
        ).copy()
    return weights


def repack_weights(parsed: ParsedModel, weights_dict: Mapping[str, np.ndarray]) -> bytes:
    """Replace all or selected arrays. Only active FP16 lanes are writable."""
    payload = bytearray(parsed.payload)
    unknown = set(weights_dict)
    for group in parsed.groups:
        weights_key = f"{group.name}.weights"
        bias_key = f"{group.name}.bias"
        if weights_key in weights_dict:
            shape = (len(group.blocks), group.output_lanes, group.input_lanes)
            weights = _checked_array(weights_dict[weights_key], shape, weights_key)
            for block, values in zip(group.blocks, weights, strict=True):
                _matrix(payload, block)[:group.output_lanes, :group.input_lanes] = values
            unknown.remove(weights_key)
        if bias_key in weights_dict:
            bias = _checked_array(weights_dict[bias_key], (group.output_lanes,), bias_key)
            np.frombuffer(payload, _FP16, group.output_lanes, group.blocks[0].bias_offset)[:] = bias
            unknown.remove(bias_key)
    if unknown:
        raise ValueError(f"unknown coefficient keys: {', '.join(sorted(unknown))}")
    return bytes(payload)


def _checked_array(array: np.ndarray, shape: tuple[int, ...], key: str) -> np.ndarray:
    array = np.asarray(array)
    if array.shape != shape or array.dtype.kind != "f" or array.dtype.itemsize != 2:
        raise ValueError(f"{key} requires a binary16 array of shape {shape}; got {array.dtype} {array.shape}")
    return array.astype(_FP16, copy=False)
