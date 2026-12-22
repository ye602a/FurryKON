"""Single-frame Dual EXPEED 6 reference. All model arithmetic uses integers."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
PINS = {
    "color": (
        "b2_purefix_v32_color",
        "816f8a02a59131888f6fcce4e0e0c7bc645ba67b55911da032578a75767c1849",
        "b0935a1aeeee1722716e3bc9982e6955e92278b38667931d72f95bd66b23b556",
    ),
    "gray": (
        "g4_v32_z7ii_gray",
        "56a9be0d6792bb2178d1845ecfe9f9b994c9c6918d107d6652ea4adac46e220a",
        "04248506833dbb4470ac3c765a1c7c6654d8305dfe36dd411452a25c448e3bc6",
    ),
}
WIDTH, HEIGHT, Q = 384, 256, 256  # Q8 image coordinates


def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return data


def assemble(spec, arrays):
    """Serialize layer-major weights and biases, then each stream's own trailer."""
    def layers(branch):
        return b"".join(arrays[f"{branch}_{i:02d}_{part}"].tobytes()
                        for i in range(len(spec["graph"][branch]["layers"]))
                        for part in ("w", "b"))

    base = layers("search") + layers("eye") + b"E6M4"
    base += arrays["base_thresholds"].tobytes() + arrays["exp_q16"].tobytes()
    if "brightness" in arrays:
        base += arrays["brightness"].tobytes()
    base += arrays["base_q31"].tobytes()
    verifier = layers("verify") + b"V32Q" + arrays["verifier_q31"].tobytes()
    f, t = spec["fusion"], spec["thresholds_q"]
    control = struct.pack("<4s9i", b"E615", f["w1"], f["refine"], *t["body"],
                          *t["head"], *t["eye"], t["strong_eye"])
    parts = {"base": base, "verifier": verifier, "control": control}
    for role, data in [*parts.items(), ("combined", base + verifier + control)]:
        info = spec if role == "combined" else spec["streams"][role]
        if len(data) != info["bytes"] or hashlib.sha256(data).hexdigest() != info["sha256"]:
            raise ValueError(f"Invalid reconstructed stream: {role}")
    return parts


def prepare(frame, branch, arrays):
    """Return a packed signed HWC input. Only search uses the luminance table."""
    if "brightness" in arrays:
        if branch == "search":
            level = (int(frame[8::16, 8::16].sum()) + 192) // 384
            y = arrays["brightness"][level >> 4, frame].astype(np.int32)
            tiles = y.reshape(64, 4, 96, 4).transpose(0, 2, 1, 3)
            sums = tiles.reshape(64, 96, 2, 2, 2, 2).sum(axis=(3, 5))
            span = np.ptp(tiles, axis=(2, 3))
            return np.dstack((((sums - 510) >> 2).reshape(64, 96, 4),
                              span.clip(max=127), span >> 1)).astype(np.int8)
        pixels = frame[..., None]
    else:
        pixels = frame[..., ::-1].astype(np.int32)
        if branch == "search":
            # Separable area integration, a single ties-to-even division by 64.
            taps = np.array([[3, 3, 2, 0, 0, 0, 0, 0],
                             [0, 0, 1, 3, 3, 1, 0, 0],
                             [0, 0, 0, 0, 0, 2, 3, 3]], dtype=np.int32)
            pixels = (taps @ pixels.reshape(32, 8, -1)).reshape(96, 48, 8, 3)
            sums = (taps @ pixels).reshape(96, 144, 3)
            pixels = (sums + 31 + ((sums >> 6) & 1)) >> 6
        if branch != "verify":
            pixels += pixels < 128
    h, w, c = pixels.shape
    packed = pixels.reshape(h // 2, 2, w // 2, 2, c).transpose(0, 2, 1, 3, 4)
    return (packed.reshape(h // 2, w // 2, 4 * c).astype(np.int16) - 128).clip(-127, 127).astype(np.int8)


def convolve(source, weights, bias, layer):
    x = source.astype(np.int32)
    if layer["k"] == 1:
        return x @ weights.astype(np.int32).T + bias
    k, step, gap = layer["k"], layer["stride"], layer["dilation"]
    radius = (k // 2) * gap
    padded = np.pad(x, ((radius, radius), (radius, radius), (0, 0)))
    windows = np.lib.stride_tricks.sliding_window_view(padded, (2 * radius + 1,) * 2, axis=(0, 1))
    patches = windows[::step, ::step, :, ::gap, ::gap]
    return np.einsum("hwcij,cij->hwc", patches, weights, dtype=np.int32) + bias


class Cascade:
    def __init__(self, model, directory=HERE / "weights"):
        if model not in PINS:
            raise ValueError("Expected color or gray")
        stem, npz_pin, spec_pin = PINS[model]
        self.spec = json.loads(checked(directory / (stem + "_spec.json"), spec_pin))
        data = checked(directory / (stem + "_int8.npz"), npz_pin)
        with np.load(io.BytesIO(data), allow_pickle=False) as archive:
            self.arrays = dict(archive)
        self.streams = assemble(self.spec, self.arrays)
        self.graph = self.spec["graph"]
        self.exp = self.arrays["exp_q16"].tolist()
        self.gray = model == "gray"

    def run(self, branch, image):
        desc = self.graph[branch]
        multipliers = self.arrays["verifier_q31" if branch == "verify" else "base_q31"]
        if branch == "eye":
            multipliers = multipliers[len(self.graph["search"]["layers"]):]
        values = {-1: prepare(image, branch, self.arrays)}
        for i, layer in enumerate(desc["layers"]):
            x = values[layer["input"]]
            if i == desc.get("pool_before_layer"):
                x = (x.sum((0, 1), keepdims=True, dtype=np.int32) >> 2).astype(np.int8)
            tag = f"{branch}_{i:02d}"
            acc = convolve(x, self.arrays[tag + "_w"], self.arrays[tag + "_b"], layer)
            y = (acc.astype(np.int64) * int(multipliers[i]) + (1 << 30)) >> 31
            if layer["skip"] >= 0:
                y += values[layer["skip"]]
            y = y.clip(-127 if layer["linear"] else 0, 127).astype(np.int8)
            if "fpn" in desc and i == desc["fpn"]["after"]:
                up = y.astype(np.int16).repeat(2, axis=0).repeat(2, axis=1)
                y = (up + values[desc["fpn"]["add"]]).clip(max=127).astype(np.int8)
            values[i] = y
        return values

    def infer(self, frame, sensitivity="normal", orientation=0):
        if sensitivity not in self.spec["sensitivity"] or orientation not in (-90, 0, 90):
            raise ValueError("Invalid sensitivity or orientation")
        if frame.dtype != np.uint8 or frame.shape not in ((256, 384, 3), (256, 384)):
            raise ValueError("Expected a 384 x 256 uint8 frame")
        if self.gray and frame.ndim == 3:
            frame = ((frame.astype(np.int32) @ [77, 150, 29] + 128) >> 8).astype(np.uint8)
        if not self.gray and frame.ndim != 3:
            raise ValueError("Expected RGB8")
        turn = int(orientation) // 90
        search = self.run("search", frame)
        desc = self.graph["search"]
        bodies = decode(search[desc["coarse"]][..., 5:10], self.exp, "body")
        heads = []
        for idx in desc["heads"]:
            heads.extend(decode(search[idx][..., :5], self.exp, "head"))
        heads = suppress(heads, "head")
        f = self.spec["fusion"]
        ranked = []
        for score, box in heads:
            crop = sample(frame, square(box, 32), 32, turn)
            values = self.run("verify", crop)
            output = values[max(values)].ravel().tolist()
            fused = (f["w1"] * (score // 8) + f["w2"] * output[0]) >> 4
            adjusted = refine(box, output, turn) if f["refine"] else box
            if area(adjusted):
                ranked.append((8 * fused, adjusted))
        ranked.sort(key=lambda item: -item[0])
        eyes = []
        if ranked:
            region = square(ranked[0][1], 64)
            values = self.run("eye", sample(frame, region, 64, turn))
            field = values[max(values)]
            eyes = decode(field[..., :5], self.exp, "eye", region, turn)

        shift = self.spec["sensitivity"][sensitivity]["offset_q"]
        thresholds = self.spec["thresholds_q"]
        search_hit = signal(ranked, eyes, thresholds, shift, 1)
        keep_hit = signal(ranked, eyes, thresholds, shift, 0)
        target, box = select_target(search_hit, thresholds["strong_eye"] + shift)
        passed = {kind: [bool(items and items[0][0] >= cut + shift) for cut in thresholds[kind]]
                  for kind, items in (("body", bodies), ("head", ranked), ("eye", eyes))}
        return dict(model=self.spec["model"], sensitivity=sensitivity, orientation=orientation,
                    canvas=[WIDTH, HEIGHT], coordinate_scale=Q, head_search_q=thresholds["head"][1] + shift,
                    stage1=heads, raw={"3": bodies, "6": ranked, "7": eyes},
                    passed=passed, search=search_hit, keep=keep_hit, target=target, box=box)


def select_target(hit, strong_eye):
    head, eye, score = hit
    if eye is not None and score >= strong_eye:
        return "eye", eye
    return ("head", head) if head else (None, None)


def area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def intersection(a, b):
    return area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def suppress(items, kind):
    limit, pct = (2, 35) if kind == "eye" else (4, 42)
    kept = []
    for score, box in sorted(items, key=lambda item: -item[0]):
        if all((100 + pct) * intersection(box, other) < pct * (area(box) + area(other))
               for _, other in kept):
            kept.append((score, box))
            if len(kept) == limit:
                break
    return kept


def decode(field, exp, kind, region=None, turn=0):
    """Top 32 cells in row-major tie order. Exponential widths use a Q16 table."""
    if turn:
        field = np.rot90(field, turn).copy()
        field[..., 1:5] = field[..., [2, 1, 4, 3]]
        field[..., 2 if turn == 1 else 1] *= -1
    h, w, _ = field.shape
    x, y, side = region or (0, 0, 0)
    if kind == "eye":
        anchors = (17, 16) if turn else (16, 17)
        anchors = tuple(v * side for v in anchors)
        divisor = 200 * 65536
    else:
        anchors = (120, 172) if kind == "body" else ({9: 76, 12: 138, 24: 48}[w],) * 2
        divisor = 2 * 65536
    rows = field.reshape(-1, 5)
    items = []
    for index in np.argsort(-rows[:, 0], kind="stable")[:32].tolist():
        score, dx, dy, lw, lh = rows[index].tolist()
        if kind != "head" and items and score < -96:
            break
        cx = x * Q + ((index % w * 16 + 8 + dx) * (side or WIDTH) * Q) // (16 * w)
        cy = y * Q + ((index // w * 16 + 8 + dy) * (side or HEIGHT) * Q) // (16 * h)
        rx, ry = ((exp[min(112, max(0, v + 64))] * a * Q + divisor // 2) // divisor
                  for v, a in zip((lw, lh), anchors))
        box = (max(0, cx - rx), max(0, cy - ry), min(WIDTH * Q, cx + rx), min(HEIGHT * Q, cy + ry))
        if area(box) and max(box[2] - box[0], box[3] - box[1]) >= Q * (2 if side else 8):
            items.append((score * 8, box))
    return suppress(items, kind)


def square(box, resolution):
    span = max(box[2] - box[0], box[3] - box[1])
    gain, minimum = (6, 24) if resolution == 32 else (5, 20)
    side = min(HEIGHT, max(minimum, (gain * span + 4 * Q - 1) // (4 * Q)))
    center = [(box[i] + box[i + 2] + Q) // (2 * Q) for i in range(2)]
    return (*[min(d - side, max(0, p - side // 2)) for d, p in zip((WIDTH, HEIGHT), center)], side)


def sample(frame, region, n, turn):
    x, y, side = region
    offsets = (np.arange(n) * 2 + 1) * side // (2 * n)
    return np.rot90(frame[y + offsets[:, None], x + offsets], -turn)


def refine(box, output, turn):
    _, dx, dy, dw, dh, _ = output
    if turn:
        dx, dy, dw, dh = turn * dy, -turn * dx, dh, dw
    edges = []
    for start, end, shift, growth, bound in zip(box[:2], box[2:], (dx, dy), (dw, dh), (WIDTH, HEIGHT)):
        extent = end - start
        center = 128 * (start + end + 1) + 2 * extent * max(-48, min(48, shift))
        radius = extent * (128 + max(-80, min(112, growth)))
        edges.append([min(bound * Q, max(0, v >> 8)) for v in (center - radius, center + radius)])
    return edges[0][0], edges[1][0], edges[0][1], edges[1][1]


def signal(heads, eyes, thresholds, shift, index):
    if not heads or heads[0][0] < thresholds["head"][index] + shift:
        return None, None, -9999
    head = heads[0][1]
    for score, eye in eyes:
        centered = all(2 * head[i] <= eye[i] + eye[i + 2] <= 2 * head[i + 2] for i in (0, 1))
        if centered and 10 * intersection(head, eye) >= 7 * area(eye) and score >= thresholds["eye"][0] + shift:
            return head, eye, score
    return head, None, -9999


def publish(outputs):
    """Publish all files atomically per file, rolling back newly created outputs on failure."""
    for path in outputs:
        if os.path.lexists(path):
            raise ValueError(f"Output already exists: {path}")
    published = []
    try:
        for path, data in outputs.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
            try:
                with temp:
                    temp.write(data)
                os.link(temp.name, path)
                published.append(path)
            finally:
                Path(temp.name).unlink(missing_ok=True)
    except BaseException:
        for path in reversed(published):
            path.unlink(missing_ok=True)
        raise


def export(model, fmt, directory):
    net = Cascade(model)
    root = HERE.parents[1]
    if (root / "tools/audit_cleanroom.py").is_file() and directory.resolve().is_relative_to(root):
        raise ValueError("Choose an export directory outside the repository")
    if fmt == "bin":
        outputs = {directory / net.spec["streams"][role]["name"]: data
                   for role, data in net.streams.items()}
    elif fmt == "c-header":
        name = f"e6_{model}"
        guard = name.upper() + "_WEIGHTS_H"
        lines = [f"#ifndef {guard}", f"#define {guard}", "#include <stdint.h>"]
        for role, data in net.streams.items():
            lines.append(f"static const uint8_t {name}_{role}[{len(data)}] = {{")
            for pos in range(0, len(data), 16):
                lines.append("    " + "".join(f"0x{x:02x}," for x in data[pos:pos + 16]))
            lines.append("};")
        lines.extend(["#endif", ""])
        outputs = {directory / (name + "_weights.h"): "\n".join(lines).encode("ascii")}
    else:
        raise ValueError("Unknown export format")
    publish(outputs)


def photo(args):
    try:
        from PIL import Image, ImageDraw, ImageOps
    except ImportError as exc:
        raise RuntimeError("Install Pillow for photo input and visualization") from exc
    with Image.open(args.image) as source:
        image = ImageOps.exif_transpose(source).convert("RGB").resize((WIDTH, HEIGHT), Image.Resampling.BOX)
    result = Cascade(args.model).infer(np.asarray(image), args.sensitivity, args.orientation)
    text = json.dumps(result, indent=2)
    outputs = {}
    if args.json_out:
        if args.json_out.suffix.lower() != ".json":
            raise ValueError("Expected .json output")
        outputs[args.json_out] = (text + "\n").encode("utf-8")
    if args.save_vis:
        if args.save_vis.suffix.lower() != ".png":
            raise ValueError("Expected .png output")
        draw = ImageDraw.Draw(image)
        for key, color in (("6", "orange"), ("7", "cyan")):
            for _, box in result["raw"][key]:
                draw.rectangle([v // Q for v in box], outline=color)
        if result["box"]:
            draw.rectangle([v // Q for v in result["box"]], outline="lime", width=2)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        outputs[args.save_vis] = buf.getvalue()
    publish(outputs)
    print(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify")
    out = commands.add_parser("export")
    infer = commands.add_parser("infer")
    for cmd in (out, infer):
        cmd.add_argument("--model", choices=PINS, required=True)
    out.add_argument("--format", choices=("bin", "c-header"), required=True)
    out.add_argument("--out-dir", type=Path, required=True)
    infer.add_argument("--image", type=Path, required=True)
    infer.add_argument("--sensitivity", choices=("low", "normal", "high"), default="normal")
    infer.add_argument("--orientation", type=int, choices=(-90, 0, 90), default=0)
    infer.add_argument("--json-out", type=Path)
    infer.add_argument("--save-vis", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "verify":
            for model in PINS:
                net = Cascade(model)
                print(model, "OK", net.spec["bytes"], "bytes", net.spec["mac"], "MAC")
                for stream in net.spec["streams"].values():
                    print(stream["name"], stream["sha256"])
        elif args.command == "export":
            export(args.model, args.format, args.out_dir)
        else:
            photo(args)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
