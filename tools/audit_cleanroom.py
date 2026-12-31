#!/usr/bin/env python3
"""Automated Clean-Room & Anti-Leakage Security Audit Gate for FurryKON Release Repository.

Check release files (including tracked paths in ignored directories) against these rules:
1. Forbidden file types / names (vendor dumps, .zplugin, precompiled .exe/.dll, keys, stock bins).
2. Binary vendor magics (PCNNP, Z8M1, ZPLUGIN) inside binary assets.
3. Local user paths, OneDrive paths, 192.168.x.x addresses and key markers.
4. Oversized unexpected files (> 2.5 MB).
5. Integrity verification of clean-room weights (.npz) & curves (.json) and required attributions.
"""
from __future__ import annotations

import hashlib
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

FORBIDDEN_EXTS = {".bin", ".eg", ".zplugin", ".exe", ".dll", ".key", ".pem", ".pfx", ".p12", ".pyc"}
FORBIDDEN_NAME_PATS = [
    re.compile(r"^P0_.*\.bin$", re.I),
    re.compile(r"^Z_\d+.*\.bin$", re.I),
    re.compile(r"SAPPLED.*\.bin$", re.I),
    re.compile(r"stock.*\.bin$", re.I),
    re.compile(r"airplane.*\.bin$", re.I),
    re.compile(r"rank_table.*\.bin$", re.I),
]
FORBIDDEN_TEXT_PATS = [
    ("local_user_path", re.compile(r"(?:[a-z]:[\\/]+(?:users|documents and settings)[\\/]+|/(?:home|Users)/)[^/\\\s]+", re.I)),
    ("personal_path_marker", re.compile(r"OneDrive|FPW参考|Z5II_Antigravity_RD|08_4090|06_实机AF轨迹录制", re.I)),
    ("lan_192_168", re.compile(r"\b192\.168\.\d+\.\d+\b")),
    ("nikon_key_marker", re.compile(r"NIKON_FW_KEY|BEGIN PRIVATE KEY", re.I)),
]
TEXT_EXTS = {".py", ".md", ".txt", ".json", ".html", ".css", ".js", ".cs", ".ps1", ".bat", ".vbs", ".gitignore", "",
             ".c", ".h", ".s", ".ld", ".inc"}

EXPECTED_CLEANROOM_SHA256 = {
    "model/weights/furrykon_754_v4_1_weights_fp16.npz": "7522e4dc2c767ed17edfb916ff06500e9978de87c27f3e35df58a55c5d0d9bd7",
    "model/weights/furrykon_754_v3_3c_weights_fp16.npz": "9969f802b70f797db61fadf1aaa467da5b5659d868c6a740b9f3590dbd2846ba",
    "model/weights/furrykon_754_v3_3c_designB_curves.json": "364788fbe86fc7e02cc0408900295df8ea394f2b50c76e83d344d8a5d636a9f9",
    "model/weights/furrykon_744_v2_swa_hbal_weights_fp16.npz": "044db71a5ac51571913e22f1d6b21c166a775ee0d1ab274a9c100d069c6a160b",
    "model/weights/furrykon_744_v2_swa_cal_weights_fp16.npz": "8e702e54c7ca5f7d1931ba0f3ff98bb3a5ebc190d2e11ca0cd847aec577168b5",
    "experimental/dual_expeed6/weights/b2_purefix_v32_color_int8.npz": "816f8a02a59131888f6fcce4e0e0c7bc645ba67b55911da032578a75767c1849",
    "experimental/dual_expeed6/weights/b2_purefix_v32_color_spec.json": "b0935a1aeeee1722716e3bc9982e6955e92278b38667931d72f95bd66b23b556",
    "experimental/dual_expeed6/weights/g4_v32_z7ii_gray_int8.npz": "56a9be0d6792bb2178d1845ecfe9f9b994c9c6918d107d6652ea4adac46e220a",
    "experimental/dual_expeed6/weights/g4_v32_z7ii_gray_spec.json": "04248506833dbb4470ac3c765a1c7c6654d8305dfe36dd411452a25c448e3bc6",
}

MAX_FILE_BYTES = 2_500_000


def _sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    errors: list[str] = []
    checked_files = 0
    total_bytes = 0

    tracked = set()
    if (REPO_ROOT / ".git").exists():
        raw_paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=REPO_ROOT)
        tracked = set(raw_paths.decode("utf-8").split("\0")) - {""}
    candidates = {p.relative_to(REPO_ROOT).as_posix() for p in REPO_ROOT.rglob("*") if p.is_file()}
    for rel in sorted(candidates | tracked):
        p = REPO_ROOT / rel
        if rel not in tracked and (rel.startswith((".git/", "build/", "work/edge_app_profile/"))
                                   or "__pycache__" in p.parts):
            continue
        if p.is_symlink():
            errors.append(f"[SYMLINK] {rel}")
            continue
        if not p.is_file():
            errors.append(f"[MISSING] {rel}")
            continue
        checked_files += 1
        sz = p.stat().st_size
        total_bytes += sz

        # 1. Extension & filename checks
        if p.suffix.lower() in FORBIDDEN_EXTS:
            errors.append(f"[FORBIDDEN EXT] {rel}")
        for pat in FORBIDDEN_NAME_PATS:
            if pat.search(p.name):
                errors.append(f"[FORBIDDEN NAME] {rel}")
        if sz > MAX_FILE_BYTES:
            errors.append(f"[OVERSIZED > 2.5MB] {rel} ({sz:,} B)")
            continue

        raw = p.read_bytes()
        # 2. Binary vendor magic scan on non-text files
        if p.suffix.lower() not in TEXT_EXTS:
            for magic in (b"PCNNP\x00\x00\x00", b"Z8M1", b"ZPLUGIN\x00"):
                if magic in raw:
                    errors.append(f"[VENDOR MAGIC {magic!r}] {rel}")
        else:
            # Skip scanning this audit script itself for its own regex strings
            if rel != "tools/audit_cleanroom.py":
                txt = raw.decode("utf-8", errors="replace")
                for label, pat in FORBIDDEN_TEXT_PATS:
                    for m in pat.finditer(txt):
                        ln = txt.count("\n", 0, m.start()) + 1
                        errors.append(f"[LEAK:{label}] {rel}:{ln} -> {m.group(0)!r}")

    # 3. Verify clean-room asset hashes
    for rel, exp in EXPECTED_CLEANROOM_SHA256.items():
        fp = REPO_ROOT / rel
        if not fp.exists():
            errors.append(f"[MISSING ASSET] {rel}")
        elif _sha256(fp) != exp:
            errors.append(f"[SHA256 MISMATCH] {rel}: got {_sha256(fp)}, expected {exp}")

    # 4. Verify required attributions & license files
    for req in ("LICENSE", "EXCEPTIONS.md", "NOTICE.md", "README.md", "AGENT_MERGE_GUIDE.md"):
        if not (REPO_ROOT / req).exists():
            errors.append(f"[MISSING REQUIRED FILE] {req}")
    for rel in ("README.md", "NOTICE.md", "studio/fpw_studio_ui.html", "studio/README.md"):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        if "折纸千野" not in txt:
            errors.append(f"[MISSING ATTRIBUTION '折纸千野'] {rel}")

    print(f"[AUDIT] Scanned {checked_files} files ({total_bytes / 1024 / 1024:.2f} MiB) under {REPO_ROOT}")
    if errors:
        print(f"[AUDIT FAILED] {len(errors)} issue(s) found:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print(f"[AUDIT PASSED] File name, size, binary magic and text pattern checks passed. "
          f"All {len(EXPECTED_CLEANROOM_SHA256)} release asset hashes, required files and attribution markers matched.")


if __name__ == "__main__":
    main()
