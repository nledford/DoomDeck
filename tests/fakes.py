"""Test doubles for application ports and helpers that build real adapters for tmp paths."""
from __future__ import annotations

import datetime
import logging
from collections.abc import Callable
from pathlib import Path

from doomdeck.application.ports import Workspace
from doomdeck.infrastructure.files import DryRunWorkspace, FileWorkspace

FIXED_NOW = datetime.datetime(2026, 6, 12, 12, 0, 0, 123456)
TEST_LOGGER = logging.getLogger("test")


class FakeClock:
    """Return a fixed moment so stamps and generated metadata are deterministic."""

    def __init__(self, moment: datetime.datetime = FIXED_NOW) -> None:
        self.moment = moment

    def now(self) -> datetime.datetime:
        return self.moment


def file_workspace(backups_dir: Path, logger: logging.Logger = TEST_LOGGER) -> FileWorkspace:
    return FileWorkspace(backups_dir, logger, FakeClock().now)


def dry_run_workspace(backups_dir: Path, logger: logging.Logger = TEST_LOGGER) -> DryRunWorkspace:
    return DryRunWorkspace(backups_dir, logger, FakeClock().now)


class RecordingWorkspace:
    """Record each workspace call by name and path, then delegate to another workspace."""

    def __init__(self, inner: Workspace) -> None:
        self.inner = inner
        self.calls: list[tuple[str, Path | None]] = []

    def names(self) -> list[str]:
        return [name for name, _path in self.calls]

    def ensure_dir(self, path: Path) -> None:
        self.calls.append(("ensure_dir", path))
        self.inner.ensure_dir(path)

    def write_text(self, path: Path, content: str, mode: int = 0o644) -> None:
        self.calls.append(("write_text", path))
        self.inner.write_text(path, content, mode)

    def write_bytes(self, path: Path, content: bytes, mode: int = 0o644) -> None:
        self.calls.append(("write_bytes", path))
        self.inner.write_bytes(path, content, mode)

    def backup(self, path: Path, label: str | None = None) -> Path | None:
        self.calls.append(("backup", path))
        return self.inner.backup(path, label)

    def copy_file(self, src: Path, dest: Path) -> None:
        self.calls.append(("copy_file", dest))
        self.inner.copy_file(src, dest)

    def remove(self, path: Path) -> None:
        self.calls.append(("remove", path))
        self.inner.remove(path)

    def apply_change(self, change: Callable[[], None]) -> None:
        self.calls.append(("apply_change", None))
        self.inner.apply_change(change)
