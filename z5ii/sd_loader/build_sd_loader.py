#!/usr/bin/env python3
"""Rebuild the observer and B3 endpoint with LLVM 21. CC BY-NC-SA 4.0 with EXCEPTIONS.md."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
IMAGE = ROOT / "sd_loader_ro_image.json"
B41_IMAGE = ROOT / "sd_loader_b41_image.json"
MANIFEST = ROOT.parent / "patch_manifest.json"
SOURCES = ("src/fk_sd_entry.S", "src/fk_sd_loader.c", "src/fk_ptp.c", "src/fk_ipu.S",
           "src/fk_sd_loader.h", "src/fk_transaction.inc", "src/fk_spans.inc", "skeleton.py",
           "linker.ld", "build_sd_loader.py")
FLAGS = ["-target", "aarch64-none-elf", "-ffreestanding", "-fno-builtin",
         "-fno-stack-protector", "-fPIE", "-fvisibility=hidden",
         "-Oz", "-Wall", "-Wextra", "-Werror", "-DFK_SD_ENABLE_754_WRITE=0"]
B41_FLAGS = FLAGS[:-1] + ["-DFK_SD_ENABLE_754_WRITE=1"]
C_FLAGS = ["-mgeneral-regs-only"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    return {name: digest((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) for name in SOURCES}


def build_tag(hashes, write=False):
    return ("b41-" if write else "b40-") + digest(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode())[:8]


def run(*cmd):
    return subprocess.check_output(cmd, cwd=ROOT, text=True)


def check_vectors(disassembly):
    # Check the linked code, including the stack slot and side of the call.
    parts = re.split(r"\bbl\s+[^\n]*<fk_register>", disassembly)
    if len(parts) != 2:
        raise ValueError("Expected one fk_register call in fk_entry")
    pattern = r"\b(str|ldr)\s+q(\d+),\s*\[sp(?:,\s*#(0x[0-9a-f]+|\d+))?\]"
    for op, part in zip(("str", "ldr"), parts):
        actual = [(insn, int(reg), int(offset or "0", 0))
                  for insn, reg, offset in re.findall(pattern, part)]
        expected = [(op, i, 16 * i) for i in range(32)]
        if sorted(actual) != expected:
            raise ValueError(f"fk_entry {op} q0..q31 stack coverage mismatch: {set(expected) - set(actual)}")


def check_elf(elf, base):
    data = elf.read_bytes()
    ident, kind, machine, _, entry, _, offset, _, _, _, _, size, count, names = struct.unpack_from(
        "<16sHHIQQQIHHHHHH", data)
    if (ident[:6], kind, machine, entry, size) != (b"\x7fELF\x02\x01", 2, 183, base, 64):
        raise ValueError("Expected little-endian AArch64 executable at the requested base")
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, offset + i * size) for i in range(count)]
    strings = sections[names][4]
    allocated = {}
    for index, typ, flags, addr, pos, length, *_ in sections:
        name = data[strings + index:].split(b"\0", 1)[0].decode()
        if length and (typ in (4, 6, 9, 19) or flags & 1):
            raise ValueError(f"Relocations, dynamic linking or writable storage in {name}")
        if length and flags & 2:
            if name not in (".text", ".rodata", ".ptp") or typ != 1:
                raise ValueError(f"Unexpected allocated section {name}")
            allocated[name] = [addr - base, length]
    if set(allocated) != {".text", ".rodata", ".ptp"} or allocated[".text"][0]:
        raise ValueError("Invalid RX layout")
    symbols = {}
    for line in run("llvm-nm-21", "--defined-only", elf).splitlines():
        addr, _, name = line.split()
        if name.startswith("fk_"):
            symbols[name] = int(addr, 16) - base
    if symbols.get("fk_entry") != 0 or any(
            name.startswith(("fk_sim", "fk_test")) for name in symbols):
        raise ValueError("Invalid target symbols")
    check_vectors(run("llvm-objdump-21", "--disassemble-symbols=fk_entry", "--no-show-raw-insn", elf))
    code = run("llvm-objdump-21", "-d", "--no-show-raw-insn", elf)
    gated = "fk_hook_ready" in symbols and "fk_hook_post" in symbols
    if gated and not all(re.search(rf"\b{op}\b", code) for op in ("ldaxr", "stlxr")):
        raise ValueError("Missing atomic admission instructions")
    if "CNTVCT_EL0" not in code.upper() or "CNTFRQ_EL0" not in code.upper():
        raise ValueError("Missing EL1 verification timer")
    for op in ("civac", "ivac"):
        if not re.search(rf"\bdc\s+{op},", code):
            raise ValueError(f"Missing dc {op} in SD loader")
    return dict(sha256=digest(data), sections=allocated, symbols=symbols,
                writable_bytes=0, relocations=0, vector_saves=32, vector_restores=32)


def build(write=False):
    flags = B41_FLAGS if write else FLAGS
    with tempfile.TemporaryDirectory(prefix="fksd-") as temp:
        path = Path(temp)
        hashes = sources()
        tag = build_tag(hashes, write)
        objects = [path / "entry.o", path / "loader.o", path / "ptp.o", path / "ipu.o"]
        for src, obj in zip(SOURCES, objects):
            extra = C_FLAGS if src.endswith(".c") else []
            run("clang-21", *flags, *extra, f'-DFK_BUILD_TAG="{tag}"', "-c", src, "-o", obj)
        checks = []
        images = []
        for base in (0x401D0000, 0x40196000):
            elf, flat = path / "sd.elf", path / "sd.img"
            run("ld.lld-21", "-T", "linker.ld", f"--defsym=IMAGE_BASE={base}",
                f"--defsym=PTP_OFFSET={0x7000 if write else 0x5000}", *objects, "-o", elf)
            checks.append(check_elf(elf, base))
            run("llvm-objcopy-21", "-O", "binary", elf, flat)
            images.append(flat.read_bytes())
        raw = images[0]
        if raw != images[1] or not 0 < len(raw) <= 65536 or len(raw) % 4:
            raise ValueError("Not a bounded, word-aligned PIC image")
        if struct.unpack_from("<Q", raw, checks[0]["symbols"]["fk_api"] + 80)[0] != 0xA04C59740:
            raise ValueError("Invalid C 1.20 volume table")
        if checks[0]["symbols"] != checks[1]["symbols"] or tag.encode() + b"\0" not in raw:
            raise ValueError("B3 symbols or build tag mismatch")
        if ("fk_hook_post" in checks[0]["symbols"]) != write:
            raise ValueError("Admission gate build mode mismatch")
        return dict(mode="gated_write_b41" if write else "readonly_observer_b40",
                    entry_offset=0, llvm=21, flags=flags, c_flags=C_FLAGS,
                    source_sha256=hashes, build_tag=tag, elf=checks, image_bytes=len(raw),
                    sha256=digest(raw), words=struct.unpack(f"<{len(raw)//4}I", raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="Refresh image and pinned cave size and digest")
    mode.add_argument("--verify-source", action="store_true", help="Compare without updating JSON")
    args = parser.parse_args()
    for write, path, key in ((False, IMAGE, "sd_loader_ro"), (True, B41_IMAGE, "sd_loader_b41")):
        refresh(args, write, path, key)


def refresh(args, write, path, key):
    image = build(write)
    content = (json.dumps(image, indent=2) + "\n").encode()
    manifest = MANIFEST.read_text(encoding="utf-8")
    cave = json.loads(manifest)["layers"][key]["cave"]
    symbols = image["elf"][0]["symbols"]
    updated = dict(cave, size=image["image_bytes"], sha256=image["sha256"],
                   check_offset=symbols["fk_ptp_check"], exec_offset=symbols["fk_ptp_exec"])
    hooks = json.loads(manifest)["layers"][key]["ipu_hooks"]
    updated["ipu_offsets"] = {
        name: [symbols[f"fk_hook_{name}"], symbols[f"fk_resume_{name}"]] for name in hooks
    }
    if args.verify_source:
        if path.read_bytes() != content or cave != updated:
            raise SystemExit("Image or pinned cave differs from LLVM 21 rebuild")
    else:
        if args.write and cave != updated:
            # Preserve other layers, including the manifest's compact arrays.
            old, new = (json.dumps(obj, indent=2).replace("\n", "\n      ") for obj in (cave, updated))
            if manifest.count(old) != 1:
                raise SystemExit("Cannot locate unique SD cave in patch manifest")
            MANIFEST.write_bytes(manifest.replace(old, new).encode())
        path.write_bytes(content)
    print(image["build_tag"], image["image_bytes"], image["sha256"], "dual-base PIC, writable=0, relocations=0, q saves/restores=32/32")


if __name__ == "__main__":
    main()
