"""Generate structural counts only, from a locally verified 754 reference."""
import argparse
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import struct
import sys

TABLE = Path(__file__).with_name("src") / "fk_spans.inc"
DIGEST = "7d6a5d53ab4832ce3d9425b9fe5ddbb2acf0d0a75eaeebdbff57d0ea2a8bdf20"
PAYLOAD = 1540550


def generate(path):
    sys.path.insert(0, str(TABLE.parents[3] / "model" / "src"))
    from pcnnp_tools.parser import parse_payload

    data = path.read_bytes()
    if len(data) == 0x8000000:
        data = data[0x25F00B0:0x2768276]
    if len(data) == PAYLOAD + 64:
        data = data[64:]
    if sha256(data).hexdigest() not in (
        "66a34f2456804699256b3c9d79da3bb241e2d5b617877b18948c37bdd898d32d",
        "60467b53e0e0d4c9001206962cb16581cb69cef99ca94d9efbadeea310573134",
    ):
        raise ValueError("Unrecognized reference payload")
    graph = parse_payload(data)
    # Build the independent byte mask from individual tensors, before RLE.
    mutable = bytearray(PAYLOAD)
    for group in graph.groups:
        for block in group.blocks:
            for lane in range(group.output_lanes):
                for channel in range(group.input_lanes):
                    at = block.header_offset + 6 + 2 * (16 * lane + channel)
                    mutable[at:at+2] = b"\1\1"
                if block.flags & 0x200:
                    at = block.header_offset + 6 + 512 + 2 * lane
                    mutable[at:at+2] = b"\1\1"
    pairs = []
    cursor = 0
    for span in graph.immutable_spans:
        if (span.start | span.end) & 1 or not cursor <= span.start < span.end <= PAYLOAD:
            raise ValueError("Invalid fixed interval")
        pairs.append(((span.start - cursor) // 2, (span.end - span.start) // 2))
        cursor = span.end
    rows = [(len(list(group)), *pair) for pair, group in groupby(pairs)]
    raw = b"".join(struct.pack("<3H", *row) for row in rows)
    expanded = b"".join((bytes([1]) * (2*s) + bytes(2*f)) * n for n, s, f in rows)
    if (sha256(raw).hexdigest() != DIGEST or expanded != mutable or
            (len(rows), len(raw), len(pairs), cursor, len(graph.mutable_spans), sum(mutable))
            != (1769, 10614, 5658, PAYLOAD, 5748, 1428744)):
        raise ValueError("Reference coverage or digest mismatch")
    return "".join("    {%d, %d, %d},\n" % r for r in rows).encode("ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    content = generate(args.reference)
    if args.write:
        TABLE.write_bytes(content)
    if TABLE.read_bytes() != content:
        raise SystemExit("Embedded span table differs from reference")
    print(DIGEST, "10614 bytes, parser byte mask matched")
