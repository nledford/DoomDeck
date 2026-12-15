"""Ports the application layer calls.

Infrastructure adapters satisfy these protocols structurally and never import this
module. The CLI composition root builds the adapters and passes them to use cases.
"""
from __future__ import annotations

import datetime
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Protocol

from doomdeck.domain.control_mapping import ControlScheme
from doomdeck.domain.downloads import ModDBDownload, ReleaseAsset
from doomdeck.domain.steam import ShortcutUpdate, SteamShortcut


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

    def backup(self, path: Path, label: str | None = None, *, replacement: str | bytes | Path | None = None) -> Path | None:
        """Copy an existing path into the backups directory and return the backup path.

        `replacement` is the content about to replace `path`, or a staged file holding it.
        When `path` is a file that already holds the same bytes, nothing is backed up
        and None is returned.
        """
        ...

    def copy_file(self, src: Path, dest: Path) -> None: ...

    def remove(self, path: Path) -> None: ...

    def apply_change(self, change: Callable[[], None]) -> None:
        """Run a multi-step change such as extracting an archive; dry-run workspaces skip it."""
        ...


class SteamLibrary(Protocol):
    """Steam's on-disk configuration formats.

    Methods read existing files and return rendered contents; callers write them
    through a Workspace so backups and dry runs apply.
    """

    def read_shortcuts(self, shortcuts_path: Path) -> tuple[SteamShortcut, ...]: ...

    def upsert_shortcut(
        self,
        shortcuts_path: Path,
        appname: str,
        exe: Path,
        start_dir: Path,
        *,
        tags: list[str],
        launch_options: str = "",
        match_exe: bool = True,
        remove_other: Callable[[str], bool] | None = None,
    ) -> ShortcutUpdate:
        """Add or update one shortcut and drop other shortcuts whose app name `remove_other` accepts."""
        ...

    def set_compat_tool(self, localconfig_path: Path, appid: int, compat_tool: str) -> str:
        """Return localconfig.vdf text with the compatibility tool set for `appid`."""
        ...

    def compat_tool_appids(self, localconfig_path: Path, appids: Iterable[int]) -> list[int] | None:
        """Return the appids that have a compatibility tool mapping, or None when the mapping is malformed."""
        ...

    def register_autosave_profile(self, configset_path: Path, profile_key: str) -> str:
        """Return Steam Input configset text that autosaves the profile stored under `profile_key`."""
        ...

    def render_input_layout(self, layout: ControlScheme, url: str | None = None) -> str: ...


class Downloader(Protocol):
    """Fetch a URL into a local file.

    Adapters enforce HTTPS, the allowed hosts, and the expected size and digests,
    and reuse an existing file unless `force` is set.
    """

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
    ) -> Path: ...


class ReleaseSource(Protocol):
    """Upstream release metadata for tools and mods published on GitHub."""

    def windows_zip_asset(self, repo: str) -> ReleaseAsset: ...

    def linux_appimage_asset(self, repo: str, *, prefer_legacy_appimage: bool) -> ReleaseAsset: ...

    def project_brutality_asset(self, repo: str) -> ReleaseAsset:
        """Return the newest Project Brutality release asset, or a source zipball for the newest commit."""
        ...

    def commit_sha(self, repo: str, ref: str, *, label: str | None = None) -> str:
        """Resolve `ref` to a full commit SHA; `label` names the repository in error messages."""
        ...


class ModDBSource(Protocol):
    """Download selection from ModDB pages."""

    def brutal_doom_download(self, channel: str) -> ModDBDownload: ...

    def wad_download(self, page_url: str) -> ModDBDownload: ...
