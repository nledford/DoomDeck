"""Filesystem workspace adapters and file comparison helpers."""
from __future__ import annotations

import datetime
import hashlib
import logging
import os
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from doomdeck.domain.timestamps import second_stamp


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def files_equal(a: Path, b: Path) -> bool:
    if not a.exists() or not b.exists():
        return False
    if a.stat().st_size != b.stat().st_size:
        return False
    return sha256_file(a) == sha256_file(b)


def backup_destination(backups_dir: Path, label: str, stamp: str) -> Path:
    base = backups_dir / f"{label}.{stamp}"
    if not base.exists():
        return base
    index = 1
    while True:
        candidate = backups_dir / f"{label}.{stamp}.{index:03d}"
        if not candidate.exists():
            return candidate
        index += 1


def _holds(path: Path, replacement: str | bytes | Path) -> bool:
    if not path.is_file():
        return False
    if isinstance(replacement, Path):
        return files_equal(path, replacement)
    content = replacement.encode("utf-8") if isinstance(replacement, str) else replacement
    return path.stat().st_size == len(content) and path.read_bytes() == content


class FileWorkspace:
    """Log and apply filesystem changes under the user's managed paths."""

    def __init__(self, backups_dir: Path, logger: logging.Logger, now: Callable[[], datetime.datetime]) -> None:
        self.backups_dir = backups_dir
        self.logger = logger
        self.now = now

    def ensure_dir(self, path: Path) -> None:
        if path.exists():
            return
        self.logger.info("Create directory: %s", path)
        self._make_dir(path)

    def write_text(self, path: Path, content: str, mode: int = 0o644) -> None:
        self.logger.info("Write file: %s", path)
        self._write(path, content, mode)

    def write_bytes(self, path: Path, content: bytes, mode: int = 0o644) -> None:
        self.logger.info("Write file: %s", path)
        self._write(path, content, mode)

    def backup(self, path: Path, label: str | None = None, *, replacement: str | bytes | Path | None = None) -> Path | None:
        if not path.exists() or (replacement is not None and _holds(path, replacement)):
            return None
        dest = backup_destination(self.backups_dir, label or path.name, second_stamp(self.now()))
        self.logger.info("Back up %s -> %s", path, dest)
        self._copy_for_backup(path, dest)
        return dest

    def copy_file(self, src: Path, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)

    def remove(self, path: Path) -> None:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()

    def apply_change(self, change: Callable[[], None]) -> None:
        change()

    def _make_dir(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)

    def _write(self, path: Path, content: str | bytes, mode: int) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent), delete=False) as text_tmp:
                text_tmp.write(content)
                tmp_path = Path(text_tmp.name)
        else:
            with tempfile.NamedTemporaryFile("wb", dir=str(path.parent), delete=False) as tmp:
                tmp.write(content)
                tmp_path = Path(tmp.name)
        os.chmod(tmp_path, mode)
        tmp_path.replace(path)

    def _copy_for_backup(self, path: Path, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if path.is_dir():
            shutil.copytree(path, dest, symlinks=True)
        else:
            shutil.copy2(path, dest)


class DryRunWorkspace(FileWorkspace):
    """Log the same filesystem changes as FileWorkspace without making them."""

    def copy_file(self, src: Path, dest: Path) -> None:
        return None

    def remove(self, path: Path) -> None:
        return None

    def apply_change(self, change: Callable[[], None]) -> None:
        return None

    def _make_dir(self, path: Path) -> None:
        return None

    def _write(self, path: Path, content: str | bytes, mode: int) -> None:
        return None

    def _copy_for_backup(self, path: Path, dest: Path) -> None:
        return None
