"""Test doubles for application ports and helpers that build real adapters for tmp paths."""
from __future__ import annotations

import datetime
import hashlib
import logging
from collections.abc import Callable, Iterable
from pathlib import Path

from doomdeck.application.ports import Workspace
from doomdeck.domain.downloads import (
    DownloadPolicy,
    DownloadVerification,
    ModDBDownload,
    ReleaseAsset,
)
from doomdeck.domain.models import DoomDeckError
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


class FakeDownloader:
    """Serve fixed bytes per URL, with the same host and integrity checks as the real downloader."""

    def __init__(self, payloads: dict[str, bytes] | None = None) -> None:
        self.payloads = dict(payloads or {})
        self.calls: list[tuple[str, Path]] = []

    def download(
        self,
        url: str,
        dest: Path,
        *,
        force: bool = False,
        headers: dict[str, str] | None = None,
        allowed_hosts: Iterable[str] | None = None,
        expected_size: int | None = None,
        expected_sha256: str | None = None,
        expected_md5: str | None = None,
    ) -> Path:
        DownloadPolicy.for_hosts(allowed_hosts).validate_url(url)
        verification = DownloadVerification(expected_size, expected_sha256, expected_md5)
        self.calls.append((url, dest))
        if not (dest.exists() and not force):
            if url not in self.payloads:
                raise DoomDeckError(f"Failed to download {url}: no fake payload")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.payloads[url])
        data = dest.read_bytes()
        verification.verify(
            dest,
            url,
            sha256=hashlib.sha256(data).hexdigest() if expected_sha256 is not None else "",
            md5=hashlib.md5(data, usedforsecurity=False).hexdigest() if expected_md5 is not None else "",
        )
        return dest


class FakeReleaseSource:
    """Return preselected release assets and commit SHAs."""

    def __init__(
        self,
        *,
        windows: dict[str, ReleaseAsset] | None = None,
        linux: dict[str, ReleaseAsset] | None = None,
        project_brutality: ReleaseAsset | None = None,
        commits: dict[tuple[str, str], str] | None = None,
    ) -> None:
        self.windows = dict(windows or {})
        self.linux = dict(linux or {})
        self.project_brutality = project_brutality
        self.commits = dict(commits or {})

    def windows_zip_asset(self, repo: str) -> ReleaseAsset:
        return self._lookup(self.windows, repo, "Windows ZIP")

    def linux_appimage_asset(self, repo: str, *, prefer_legacy_appimage: bool) -> ReleaseAsset:
        return self._lookup(self.linux, repo, "Linux AppImage")

    def project_brutality_asset(self, repo: str) -> ReleaseAsset:
        if self.project_brutality is None:
            raise DoomDeckError(f"Could not read Project Brutality release metadata for {repo}")
        return self.project_brutality

    def commit_sha(self, repo: str, ref: str, *, label: str | None = None) -> str:
        try:
            return self.commits[(repo, ref)]
        except KeyError:
            raise DoomDeckError(f"Could not understand GitHub commit metadata for {label or repo}") from None

    @staticmethod
    def _lookup(assets: dict[str, ReleaseAsset], repo: str, label: str) -> ReleaseAsset:
        try:
            return assets[repo]
        except KeyError:
            raise DoomDeckError(f"Could not identify a suitable {label} for {repo}") from None


class FakeModDBSource:
    """Return preselected ModDB downloads by Brutal Doom channel or WAD page URL."""

    def __init__(
        self,
        *,
        brutal_doom: dict[str, ModDBDownload] | None = None,
        wads: dict[str, ModDBDownload] | None = None,
    ) -> None:
        self.brutal_doom = dict(brutal_doom or {})
        self.wads = dict(wads or {})

    def brutal_doom_download(self, channel: str) -> ModDBDownload:
        try:
            return self.brutal_doom[channel]
        except KeyError:
            raise DoomDeckError(f"Could not find a suitable Brutal Doom ModDB download for channel '{channel}'") from None

    def wad_download(self, page_url: str) -> ModDBDownload:
        try:
            return self.wads[page_url]
        except KeyError:
            raise DoomDeckError(f"Could not read ModDB page {page_url}") from None
