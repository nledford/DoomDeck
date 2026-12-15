"""Test doubles for application ports and helpers that build real adapters for tmp paths."""
from __future__ import annotations

import datetime
import hashlib
import json
import logging
import zlib
from collections.abc import Callable, Iterable
from pathlib import Path

from doomdeck.application.doomrunner import launcher_slug
from doomdeck.application.ports import Workspace
from doomdeck.domain.control_mapping import ControlScheme
from doomdeck.domain.downloads import (
    DownloadPolicy,
    DownloadVerification,
    ModDBDownload,
    ReleaseAsset,
)
from doomdeck.domain.models import Dirs, DoomDeckError
from doomdeck.domain.presets import (
    PRESET_MANIFEST_SCHEMA,
    EngineSpec,
    Preset,
    PresetManifest,
)
from doomdeck.domain.steam import ShortcutUpdate, SteamShortcut, compat_mapping_key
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

    def backup(self, path: Path, label: str | None = None, *, replacement: str | bytes | Path | None = None) -> Path | None:
        self.calls.append(("backup", path))
        return self.inner.backup(path, label, replacement=replacement)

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
    """Serve fixed bytes per URL, with the same host and integrity checks as the real downloader.

    A dry run checks the URL and any existing file, then returns the destination without writing.
    """

    def __init__(self, payloads: dict[str, bytes] | None = None, *, dry_run: bool = False) -> None:
        self.payloads = payloads if payloads is not None else {}
        self.dry_run = dry_run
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
        if dest.exists() and not force:
            self._verify(dest, url, verification)
            return dest
        if self.dry_run:
            return dest
        if url not in self.payloads:
            raise DoomDeckError(f"Failed to download {url}: no fake payload")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        tmp.write_bytes(self.payloads[url])
        try:
            self._verify(tmp, url, verification)
        except DoomDeckError:
            tmp.unlink()
            raise
        tmp.replace(dest)
        return dest

    @staticmethod
    def _verify(path: Path, url: str, verification: DownloadVerification) -> None:
        data = path.read_bytes()
        verification.verify(
            path,
            url,
            sha256=hashlib.sha256(data).hexdigest() if verification.expected_sha256 is not None else "",
            md5=hashlib.md5(data, usedforsecurity=False).hexdigest() if verification.expected_md5 is not None else "",
        )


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


class FakeSteamLibrary:
    """Keep Steam shortcuts, compatibility tools, and Input registrations in small JSON documents."""

    def read_shortcuts(self, shortcuts_path: Path) -> tuple[SteamShortcut, ...]:
        return tuple(
            SteamShortcut(entry["appname"], entry["exe"], self._appid(entry, shortcuts_path))
            for entry in self._shortcuts(shortcuts_path).values()
        )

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
        shortcuts = self._shortcuts(shortcuts_path)
        exe_value = f'"{exe}"'
        key = next(
            (key for key, entry in shortcuts.items() if entry["appname"] == appname or (match_exe and entry["exe"] == exe_value)),
            None,
        )
        created = key is None
        if key is None:
            key = str(next(index for index in range(len(shortcuts) + 1) if str(index) not in shortcuts))
        appid = zlib.crc32(f"{exe_value}{appname}".encode()) | 0x80000000
        shortcuts[key] = {"appname": appname, "exe": exe_value, "appid": appid - 0x100000000}
        removed = []
        for other_key, entry in list(shortcuts.items()):
            if other_key != key and remove_other is not None and remove_other(entry["appname"]):
                del shortcuts[other_key]
                removed.append(entry["appname"] or other_key)
        content = json.dumps({"shortcuts": shortcuts}).encode("utf-8")
        return ShortcutUpdate(shortcuts[key]["appid"], key, created, tuple(removed), content)

    def set_compat_tool(self, localconfig_path: Path, appid: int, compat_tool: str) -> str:
        document = self._load(localconfig_path, {})
        mapping = document.setdefault("compat_tools", {})
        if not isinstance(mapping, dict):
            raise DoomDeckError("Steam text VDF key is not an object: compat_tools")
        mapping[compat_mapping_key(appid)] = {"name": compat_tool}
        return json.dumps(document)

    def compat_tool_appids(self, localconfig_path: Path, appids: Iterable[int]) -> list[int] | None:
        mapping = self._load(localconfig_path, {}).get("compat_tools", {})
        if not isinstance(mapping, dict):
            return None
        return [appid for appid in appids if isinstance(mapping.get(compat_mapping_key(appid)), dict)]

    def register_autosave_profile(self, configset_path: Path, profile_key: str) -> str:
        document = self._load(configset_path, {"controller_config": {}})
        document.setdefault("controller_config", {})[profile_key] = {"autosave": "1"}
        return json.dumps(document)

    def render_input_layout(self, layout: ControlScheme, url: str | None = None) -> str:
        return json.dumps({"title": layout.name, "url": url or "template://doomdeck_hybrid_kbm.vdf"})

    @classmethod
    def _shortcuts(cls, shortcuts_path: Path) -> dict[str, dict]:
        shortcuts = cls._load(shortcuts_path, {"shortcuts": {}}).get("shortcuts")
        if not isinstance(shortcuts, dict):
            raise DoomDeckError("shortcuts.vdf does not contain a top-level shortcuts object")
        return shortcuts

    @staticmethod
    def _appid(entry: dict, shortcuts_path: Path) -> int | None:
        appid = entry.get("appid")
        if appid is None:
            return None
        try:
            return int(appid)
        except (TypeError, ValueError) as exc:
            raise DoomDeckError(
                f"Steam shortcut {entry['appname']!r} in {shortcuts_path} has a malformed appid: {appid!r}"
            ) from exc

    @staticmethod
    def _load(path: Path, empty: dict) -> dict:
        if not path.exists() or not path.read_text(encoding="utf-8").strip():
            return empty
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise DoomDeckError(f"Could not parse {path}: {exc}") from exc


def make_doomrunner_preset(dirs: Dirs, name: str, profile: str, files: tuple[Path, ...] = ()) -> Preset:
    """Build a UZDoom preset with the given profile and mod files."""
    return Preset(
        name=name,
        category=name,
        engine="UZDoom",
        iwad=dirs.iwads / "DOOM2.WAD",
        files=files,
        config=dirs.uzdoom_config / profile / "uzdoom.ini",
        autoexec=dirs.uzdoom_config / profile / "autoexec.cfg",
        launcher=dirs.launchers / f"{launcher_slug(name)}.sh",
    )


def make_doomrunner_manifest(dirs: Dirs, *presets: Preset, content_groups: dict[str, object] | None = None) -> PresetManifest:
    """Build a UZDoom preset manifest around the given presets."""
    return PresetManifest(
        schema=PRESET_MANIFEST_SCHEMA,
        generated_at="2026-06-12T12:00:00",
        root=dirs.root,
        engine=EngineSpec(
            name="UZDoom",
            executable=dirs.uzdoom / "uzdoom.exe",
            family="UZDoom/ZDoom",
            config_directory=dirs.uzdoom_config,
            data_directory=dirs.root,
        ),
        iwad_directory=dirs.iwads,
        pwad_directory=dirs.pwads,
        mod_directories={"brutal_doom": dirs.brutal},
        presets=presets,
    ).model_copy(update={"content_groups": content_groups})
