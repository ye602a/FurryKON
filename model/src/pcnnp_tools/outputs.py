"""Preflight inputs and stage outputs on their destination volumes."""
from contextlib import ExitStack
import os
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile


def basename(name: str) -> str:
    if (not isinstance(name, str) or not name or name in (".", "..")
            or name.rstrip(" .") != name or
            re.fullmatch(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])",
                         name.partition(".")[0].rstrip(), re.I)
            or any(ord(c) < 32 or c in '/\\:*?"<>|' for c in name)):
        raise ValueError(f"Expected a single portable filename: {name!r}")
    return name


def check_outputs(inputs, outputs):
    seen = [Path(p) for p in inputs if p is not None]
    for path in outputs:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Unsafe output path: {path}")
        for other in seen:
            if (path.resolve() == other.resolve() or
                    (path.exists() and other.exists() and os.path.samefile(path, other))):
                raise ValueError(f"Output conflict: {path} aliases {other}")
        seen.append(path)


class OutputBatch(ExitStack):
    """Publish each file atomically, rolling back earlier replacements on error."""

    def __init__(self, inputs):
        super().__init__()
        self.inputs = list(inputs)
        self.files = {}

    def _temp(self, dest):
        with NamedTemporaryFile(dir=dest.parent, prefix=".fk-", suffix=dest.suffix, delete=False) as f:
            path = Path(f.name)
        self.callback(path.unlink, missing_ok=True)
        return path

    def _ensure_directory(self, directory):
        if directory.is_dir():
            return
        if directory.parent != directory:
            self._ensure_directory(directory.parent)
        try:
            directory.mkdir()
        except FileExistsError:
            if not directory.is_dir():
                raise
        else:
            self.callback(self._discard_empty, directory)

    @staticmethod
    def _discard_empty(directory):
        # Remove only empty folders created by this batch. Never recurse.
        try:
            directory.rmdir()
        except OSError:
            pass

    def stage(self, dest: Path) -> Path:
        check_outputs([*self.inputs, *self.files], [dest])
        self._ensure_directory(dest.parent)
        staged = self._temp(dest)
        self.files[dest] = staged
        return staged

    def publish(self):
        check_outputs(self.inputs, self.files)
        replaced = []
        try:
            for dest, staged in self.files.items():
                backup = None
                if dest.exists():
                    backup = self._temp(dest)
                    shutil.copyfile(dest, backup)
                os.replace(staged, dest)
                replaced.append((dest, backup))
        except BaseException:
            for dest, backup in reversed(replaced):
                if backup is None:
                    dest.unlink(missing_ok=True)
                else:
                    os.replace(backup, dest)
            raise
