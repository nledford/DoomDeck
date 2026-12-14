"""Ports the application layer calls.

Infrastructure adapters satisfy these protocols structurally and never import this
module. The CLI composition root builds the adapters and passes them to use cases.
"""
from __future__ import annotations

import datetime
from collections.abc import Callable
from pathlib import Path
from typing import Protocol


class Clock(Protocol):
    """Source of the current local time for stamps and generated metadata."""

    def now(self) -> datetime.datetime: ...


class Workspace(Protocol):
    """Filesystem changes a use case makes; a dry-run workspace logs them without writing.

    Every method logs the same message in real and dry-run modes, so use cases
    never branch on dry-run state to write or skip a file.
    """

    def ensure_dir(self, path: Path) -> None: ...

    def write_text(self, path: Path, content: str, mode: int = 0o644) -> None: ...

    def write_bytes(self, path: Path, content: bytes, mode: int = 0o644) -> None: ...

    def backup(self, path: Path, label: str | None = None) -> Path | None:
        """Copy an existing path into the backups directory and return the backup path."""
        ...

    def copy_file(self, src: Path, dest: Path) -> None: ...

    def remove(self, path: Path) -> None: ...

    def apply_change(self, change: Callable[[], None]) -> None:
        """Run a multi-step change such as extracting an archive; dry-run workspaces skip it."""
        ...
