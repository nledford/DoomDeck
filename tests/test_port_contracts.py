"""Contract tests: each port's fake and real adapter pass the same assertions."""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import logging
import stat
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from fakes import (
    FakeClock,
    FakeDownloader,
    FakeModDBSource,
    FakeReleaseSource,
    FakeSteamLibrary,
    RecordingWorkspace,
)
from typing_extensions import Self

from doomdeck.application.control_mapping import build_default_control_scheme
from doomdeck.application.ports import (
    Clock,
    Downloader,
    ModDBSource,
    ReleaseSource,
    SteamLibrary,
    Workspace,
)
from doomdeck.domain.downloads import DownloadPolicy, ModDBDownload, ReleaseAsset
from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure import downloads, github_releases, moddb
from doomdeck.infrastructure.binary_vdf import (
    BKV_OBJECT,
    BKV_STRING,
    BinaryVDF,
    BKVValue,
)
from doomdeck.infrastructure.clock import SystemClock
from doomdeck.infrastructure.downloads import HttpDownloader
from doomdeck.infrastructure.files import DryRunWorkspace, FileWorkspace
from doomdeck.infrastructure.github_releases import GitHubReleaseSource
from doomdeck.infrastructure.moddb import ModDBPageSource
from doomdeck.infrastructure.steam_library import VdfSteamLibrary
from doomdeck.infrastructure.steam_shortcuts import (
    empty_shortcuts_root,
    make_shortcut_entry,
    shortcut_entries,
)

LOGGER = logging.getLogger("test.ports")


# Clock


@pytest.mark.parametrize("make_clock", [FakeClock, SystemClock], ids=["fake", "system"])
def test_clock_returns_naive_local_time_that_does_not_go_backwards(make_clock: Callable[[], Clock]) -> None:
    clock = make_clock()

    first = clock.now()
    second = clock.now()

    assert isinstance(first, datetime.datetime)
    assert first.tzinfo is None
    assert second >= first


# Workspace
#
# Workspace has no fake: tests run FileWorkspace and DryRunWorkspace on tmp paths. RecordingWorkspace is a
# spy that delegates to one of them, so it runs here only to check that wrapping a workspace changes nothing.


def _file_workspace(backups: Path) -> Workspace:
    return FileWorkspace(backups, LOGGER, FakeClock().now)


def _recording_workspace(backups: Path) -> Workspace:
    return RecordingWorkspace(FileWorkspace(backups, LOGGER, FakeClock().now))


WRITING_WORKSPACES = pytest.mark.parametrize(
    "make_workspace", [_recording_workspace, _file_workspace], ids=["recording-spy", "file"]
)


@WRITING_WORKSPACES
def test_workspace_writes_files_with_requested_mode(tmp_path: Path, make_workspace: Callable[[Path], Workspace]) -> None:
    workspace = make_workspace(tmp_path / "backups")
    text_path = tmp_path / "nested" / "launcher.sh"
    bytes_path = tmp_path / "nested" / "shortcuts.vdf"

    workspace.ensure_dir(tmp_path / "made")
    workspace.write_text(text_path, "#!/usr/bin/env bash\n", mode=0o755)
    workspace.write_bytes(bytes_path, b"\x00shortcuts\x08")

    assert (tmp_path / "made").is_dir()
    assert text_path.read_text(encoding="utf-8") == "#!/usr/bin/env bash\n"
    assert stat.S_IMODE(text_path.stat().st_mode) == 0o755
    assert bytes_path.read_bytes() == b"\x00shortcuts\x08"


@WRITING_WORKSPACES
def test_workspace_backs_up_copies_and_removes(tmp_path: Path, make_workspace: Callable[[Path], Workspace]) -> None:
    backups = tmp_path / "backups"
    workspace = make_workspace(backups)
    source = tmp_path / "options.json"
    source.write_text("original\n", encoding="utf-8")
    applied: list[str] = []

    backup = workspace.backup(source, label="doomrunner-options.json")
    workspace.copy_file(source, tmp_path / "iwads" / "DOOM2.WAD")
    workspace.remove(source)
    workspace.apply_change(lambda: applied.append("changed"))

    assert backup is not None
    assert backup == backups / "doomrunner-options.json.20260612-120000"
    assert backup.read_text(encoding="utf-8") == "original\n"
    assert (tmp_path / "iwads" / "DOOM2.WAD").read_text(encoding="utf-8") == "original\n"
    assert not source.exists()
    assert applied == ["changed"]
    assert workspace.backup(tmp_path / "missing.json") is None


REPLACEMENT_FORMS = pytest.mark.parametrize(
    "replacement",
    [lambda staged: staged.read_text(encoding="utf-8"), lambda staged: staged.read_bytes(), lambda staged: staged],
    ids=["text", "bytes", "staged-file"],
)


@WRITING_WORKSPACES
@REPLACEMENT_FORMS
def test_workspace_skips_backup_when_replacement_matches(
    tmp_path: Path, make_workspace: Callable[[Path], Workspace], replacement: Callable[[Path], str | bytes | Path]
) -> None:
    backups = tmp_path / "backups"
    workspace = make_workspace(backups)
    source = tmp_path / "shortcuts.vdf"
    source.write_text("original\n", encoding="utf-8")
    staged = tmp_path / "shortcuts.vdf.tmp"
    staged.write_text("original\n", encoding="utf-8")

    backup = workspace.backup(source, label="shortcuts.vdf", replacement=replacement(staged))

    assert backup is None
    assert not backups.exists()


@WRITING_WORKSPACES
@REPLACEMENT_FORMS
def test_workspace_backs_up_old_content_once_when_replacement_differs(
    tmp_path: Path, make_workspace: Callable[[Path], Workspace], replacement: Callable[[Path], str | bytes | Path]
) -> None:
    backups = tmp_path / "backups"
    workspace = make_workspace(backups)
    source = tmp_path / "shortcuts.vdf"
    source.write_text("original\n", encoding="utf-8")
    staged = tmp_path / "shortcuts.vdf.tmp"
    staged.write_text("changed\n", encoding="utf-8")

    backup = workspace.backup(source, label="shortcuts.vdf", replacement=replacement(staged))

    assert backup == backups / "shortcuts.vdf.20260612-120000"
    assert [path.read_text(encoding="utf-8") for path in backups.iterdir()] == ["original\n"]


def test_dry_run_workspace_reports_only_backups_of_changing_files(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    backups = tmp_path / "backups"
    unchanged = tmp_path / "localconfig.vdf"
    unchanged.write_text("same\n", encoding="utf-8")
    changing = tmp_path / "shortcuts.vdf"
    changing.write_bytes(b"old")
    workspace = DryRunWorkspace(backups, LOGGER, FakeClock().now)

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        skipped = workspace.backup(unchanged, replacement="same\n")
        reported = workspace.backup(changing, replacement=b"new")

    assert skipped is None
    assert reported == backups / "shortcuts.vdf.20260612-120000"
    assert [record.getMessage() for record in caplog.records] == [f"Back up {changing} -> {reported}"]
    assert not backups.exists()
    assert changing.read_bytes() == b"old"


def test_dry_run_workspace_logs_the_same_changes_without_writing(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    def exercise(root: Path, workspace: Workspace) -> list[str]:
        root.mkdir()
        existing = root / "options.json"
        existing.write_text("original\n", encoding="utf-8")
        applied: list[str] = []
        caplog.clear()
        workspace.ensure_dir(root / "made")
        workspace.write_text(root / "config.ini", "text")
        workspace.write_bytes(root / "shortcuts.vdf", b"bytes")
        workspace.backup(existing)
        workspace.copy_file(existing, root / "copy.json")
        workspace.remove(existing)
        workspace.apply_change(lambda: applied.append("changed"))
        assert applied == ([] if isinstance(workspace, DryRunWorkspace) else ["changed"])
        return [record.getMessage().replace(str(root), "<root>") for record in caplog.records]

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        real_messages = exercise(tmp_path / "real", FileWorkspace(tmp_path / "real" / "backups", LOGGER, FakeClock().now))
        dry_messages = exercise(tmp_path / "dry", DryRunWorkspace(tmp_path / "dry" / "backups", LOGGER, FakeClock().now))

    assert dry_messages == real_messages
    assert sorted(path.name for path in (tmp_path / "dry").iterdir()) == ["options.json"]


def test_dry_run_workspace_reports_a_directory_backup_without_copying(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    backups = tmp_path / "backups"
    source = tmp_path / "uzdoom"
    (source / "saves").mkdir(parents=True)
    (source / "saves" / "save01.zds").write_bytes(b"save")
    workspace = DryRunWorkspace(backups, LOGGER, FakeClock().now)

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        backup = workspace.backup(source)

    assert backup == backups / "uzdoom.20260612-120000"
    assert [record.getMessage() for record in caplog.records] == [f"Back up {source} -> {backup}"]
    assert not backups.exists()


def test_dry_run_workspace_skips_a_change_and_the_writes_inside_it(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    backups = tmp_path / "backups"
    existing = tmp_path / "mods" / "brutal-doom.pk3"
    existing.parent.mkdir()
    existing.write_bytes(b"old payload")
    workspace = DryRunWorkspace(backups, LOGGER, FakeClock().now)

    def install() -> None:
        workspace.backup(existing)
        workspace.write_bytes(existing, b"new payload")
        workspace.write_text(tmp_path / "mods" / "brutal-doom.json", "{}\n")
        (tmp_path / "mods" / "extracted").mkdir()

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        workspace.apply_change(install)

    assert caplog.records == []
    assert sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*")) == ["mods", "mods/brutal-doom.pk3"]
    assert existing.read_bytes() == b"old payload"


# SteamLibrary


@pytest.mark.parametrize("make_library", [FakeSteamLibrary, VdfSteamLibrary], ids=["fake", "real"])
def test_steam_library_upserts_one_shortcut_and_removes_duplicates(
    tmp_path: Path, make_library: Callable[[], SteamLibrary]
) -> None:
    library = make_library()
    shortcuts_path = tmp_path / "shortcuts.vdf"
    assert library.read_shortcuts(shortcuts_path) == ()

    first = library.upsert_shortcut(shortcuts_path, "Old Tool", Path("/old/tool.exe"), Path("/old"), tags=["Tools"])
    shortcuts_path.write_bytes(first.content)
    second = library.upsert_shortcut(shortcuts_path, "Doom Runner", Path("/games/DoomRunner.exe"), Path("/games"), tags=["Doom"])
    shortcuts_path.write_bytes(second.content)
    again = library.upsert_shortcut(
        shortcuts_path,
        "Doom Runner",
        Path("/games/DoomRunner.exe"),
        Path("/games"),
        tags=["Doom"],
        remove_other=lambda name: name == "Old Tool",
    )
    shortcuts_path.write_bytes(again.content)

    assert first.created and second.created and not again.created
    assert again.appid == second.appid
    assert again.removed == ("Old Tool",)
    shortcuts = library.read_shortcuts(shortcuts_path)
    assert [(shortcut.appname, shortcut.exe, shortcut.appid) for shortcut in shortcuts] == [
        ("Doom Runner", '"/games/DoomRunner.exe"', second.appid)
    ]


@pytest.mark.parametrize("make_library", [FakeSteamLibrary, VdfSteamLibrary], ids=["fake", "real"])
def test_steam_library_records_compat_tools_and_input_profiles(
    tmp_path: Path, make_library: Callable[[], SteamLibrary]
) -> None:
    library = make_library()
    localconfig = tmp_path / "localconfig.vdf"
    configset = tmp_path / "configset_controller_neptune.vdf"
    layout = build_default_control_scheme()

    localconfig.write_text(library.set_compat_tool(localconfig, -5, "proton_10"), encoding="utf-8")
    configset.write_text(library.register_autosave_profile(configset, "doom runner"), encoding="utf-8")

    assert library.compat_tool_appids(localconfig, [-5, 42]) == [-5]
    assert "doom runner" in configset.read_text(encoding="utf-8")
    assert "autosave" in configset.read_text(encoding="utf-8")
    assert layout.name in library.render_input_layout(layout)
    assert "autosave://profile.vdf" in library.render_input_layout(layout, url="autosave://profile.vdf")


class _FakeSteamDocuments:
    """Write the JSON documents FakeSteamLibrary reads."""

    library = FakeSteamLibrary

    @staticmethod
    def shortcuts_without_shortcuts_object() -> bytes:
        return json.dumps({"other": {}}).encode("utf-8")

    @staticmethod
    def doom_runner_shortcut(appid: str | None) -> bytes:
        entry: dict[str, str] = {"appname": "Doom Runner", "exe": '"/games/DoomRunner.exe"'}
        if appid is not None:
            entry["appid"] = appid
        return json.dumps({"shortcuts": {"0": entry}}).encode("utf-8")

    @staticmethod
    def localconfig(compat_mapping: object | None) -> str:
        return json.dumps({} if compat_mapping is None else {"compat_tools": compat_mapping})


class _VdfSteamDocuments:
    """Write the binary and text VDF files VdfSteamLibrary reads."""

    library = VdfSteamLibrary

    @staticmethod
    def shortcuts_without_shortcuts_object() -> bytes:
        return BinaryVDF.dumps(OrderedDict({"other": BKVValue(BKV_OBJECT, OrderedDict())}))

    @staticmethod
    def doom_runner_shortcut(appid: str | None) -> bytes:
        root = empty_shortcuts_root()
        entry = make_shortcut_entry("Doom Runner", Path("/games/DoomRunner.exe"), Path("/games"), tags=[])
        fields = cast(OrderedDict[str, BKVValue], entry.value)
        if appid is None:
            del fields["appid"]
        else:
            fields["appid"] = BKVValue(BKV_STRING, appid)
        shortcut_entries(root)["0"] = entry
        return BinaryVDF.dumps(root)

    @staticmethod
    def localconfig(compat_mapping: object | None) -> str:
        steam: dict[str, object] = {} if compat_mapping is None else {"CompatToolMapping": compat_mapping}
        return _text_vdf("UserLocalConfigStore", {"Software": {"Valve": {"Steam": steam}}})


def _text_vdf(key: str, value: object) -> str:
    if isinstance(value, dict):
        body = "".join(_text_vdf(child_key, child) for child_key, child in cast(dict[str, object], value).items())
        return f'"{key}"\n{{\n{body}}}\n'
    return f'"{key}" "{value}"\n'


SteamDocuments = _FakeSteamDocuments | _VdfSteamDocuments
STEAM_DOCUMENTS = pytest.mark.parametrize("documents", [_FakeSteamDocuments(), _VdfSteamDocuments()], ids=["fake", "real"])


@STEAM_DOCUMENTS
def test_steam_library_rejects_shortcuts_without_a_shortcuts_object(tmp_path: Path, documents: SteamDocuments) -> None:
    library = documents.library()
    shortcuts_path = tmp_path / "shortcuts.vdf"
    shortcuts_path.write_bytes(documents.shortcuts_without_shortcuts_object())

    with pytest.raises(DoomDeckError, match="top-level shortcuts object"):
        library.read_shortcuts(shortcuts_path)
    with pytest.raises(DoomDeckError, match="top-level shortcuts object"):
        library.upsert_shortcut(shortcuts_path, "Doom Runner", Path("/games/DoomRunner.exe"), Path("/games"), tags=[])


@STEAM_DOCUMENTS
def test_steam_library_reads_shortcut_appids_and_rejects_malformed_ones(tmp_path: Path, documents: SteamDocuments) -> None:
    library = documents.library()
    shortcuts_path = tmp_path / "shortcuts.vdf"

    shortcuts_path.write_bytes(documents.doom_runner_shortcut("42"))
    assert [shortcut.appid for shortcut in library.read_shortcuts(shortcuts_path)] == [42]
    shortcuts_path.write_bytes(documents.doom_runner_shortcut(None))
    assert [shortcut.appid for shortcut in library.read_shortcuts(shortcuts_path)] == [None]
    shortcuts_path.write_bytes(documents.doom_runner_shortcut("not-a-number"))
    with pytest.raises(DoomDeckError) as error:
        library.read_shortcuts(shortcuts_path)
    assert str(error.value) == f"Steam shortcut 'Doom Runner' in {shortcuts_path} has a malformed appid: 'not-a-number'"


@STEAM_DOCUMENTS
@pytest.mark.parametrize(
    ("compat_mapping", "expected"),
    [
        (None, []),
        ({}, []),
        ({"4294967291": "proton_10"}, []),
        ({"4294967291": {"name": "proton_10"}}, [-5]),
        ("not a block", None),
    ],
    ids=["no-mapping", "empty-mapping", "entry-not-a-block", "mapped", "mapping-not-a-block"],
)
def test_steam_library_reads_compat_tool_mappings(
    tmp_path: Path, documents: SteamDocuments, compat_mapping: object | None, expected: list[int] | None
) -> None:
    localconfig = tmp_path / "localconfig.vdf"
    localconfig.write_text(documents.localconfig(compat_mapping), encoding="utf-8")

    assert documents.library().compat_tool_appids(localconfig, [-5, 42]) == expected


@STEAM_DOCUMENTS
def test_steam_library_refuses_to_set_a_compat_tool_in_a_malformed_mapping(tmp_path: Path, documents: SteamDocuments) -> None:
    localconfig = tmp_path / "localconfig.vdf"
    localconfig.write_text(documents.localconfig("not a block"), encoding="utf-8")

    with pytest.raises(DoomDeckError, match="is not an object"):
        documents.library().set_compat_tool(localconfig, -5, "proton_10")


# Downloader


class _Response:
    def __init__(self, payload: bytes, url: str) -> None:
        self._stream = io.BytesIO(payload)
        self.url = url
        self.headers: dict[str, str] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def geturl(self) -> str:
        return self.url


def _real_downloader(payloads: dict[str, bytes], monkeypatch: pytest.MonkeyPatch, *, dry_run: bool = False) -> Downloader:
    def open_url(request: urllib.request.Request, _policy: DownloadPolicy, timeout: int) -> _Response:
        if request.full_url not in payloads:
            raise DoomDeckError(f"Failed to download {request.full_url}: offline")
        return _Response(payloads[request.full_url], request.full_url)

    monkeypatch.setattr(downloads, "_open_url", open_url)
    return HttpDownloader(LOGGER, "test-agent", dry_run=dry_run)


def _fake_downloader(payloads: dict[str, bytes], _monkeypatch: pytest.MonkeyPatch, *, dry_run: bool = False) -> Downloader:
    return FakeDownloader(payloads, dry_run=dry_run)


DOWNLOADERS = pytest.mark.parametrize("make_downloader", [_fake_downloader, _real_downloader], ids=["fake", "real"])
PAYLOAD_URL = "https://example.test/mod.pk3"
PAYLOAD = b"mod bytes"


@DOWNLOADERS
def test_downloader_writes_verified_payload_and_reuses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_downloader: Callable[..., Downloader]
) -> None:
    payloads = {PAYLOAD_URL: PAYLOAD}
    downloader = make_downloader(payloads, monkeypatch)
    dest = tmp_path / "downloads" / "mod.pk3"
    sha256 = hashlib.sha256(PAYLOAD).hexdigest()

    first = downloader.download(PAYLOAD_URL, dest, allowed_hosts={"example.test"}, expected_size=len(PAYLOAD), expected_sha256=sha256)
    payloads[PAYLOAD_URL] = b"changed upstream"
    reused = downloader.download(PAYLOAD_URL, dest, allowed_hosts={"example.test"}, expected_sha256=sha256)
    forced = downloader.download(PAYLOAD_URL, dest, force=True)

    assert first == reused == forced == dest
    assert forced.read_bytes() == b"changed upstream"


@DOWNLOADERS
def test_downloader_rejects_untrusted_urls_and_bad_digests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_downloader: Callable[..., Downloader]
) -> None:
    downloader = make_downloader({PAYLOAD_URL: PAYLOAD, "http://example.test/mod.pk3": PAYLOAD}, monkeypatch)
    dest = tmp_path / "mod.pk3"

    with pytest.raises(DoomDeckError, match="not allowed"):
        downloader.download(PAYLOAD_URL, dest, allowed_hosts={"moddb.com"})
    with pytest.raises(DoomDeckError, match="https"):
        downloader.download("http://example.test/mod.pk3", dest)
    with pytest.raises(DoomDeckError, match="checksum mismatch"):
        downloader.download(PAYLOAD_URL, dest, expected_md5="0" * 32)

    assert list(tmp_path.iterdir()) == []


@DOWNLOADERS
def test_downloader_dry_run_checks_requests_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_downloader: Callable[..., Downloader]
) -> None:
    downloader = make_downloader({PAYLOAD_URL: PAYLOAD}, monkeypatch, dry_run=True)
    downloads_dir = tmp_path / "downloads"
    existing = tmp_path / "existing.pk3"
    existing.write_bytes(PAYLOAD)

    planned = downloader.download(PAYLOAD_URL, downloads_dir / "mod.pk3", expected_sha256="0" * 64)
    unknown = downloader.download("https://example.test/unknown.pk3", downloads_dir / "unknown.pk3")
    reused = downloader.download(PAYLOAD_URL, existing, expected_sha256=hashlib.sha256(PAYLOAD).hexdigest())
    with pytest.raises(DoomDeckError, match="https"):
        downloader.download("http://example.test/mod.pk3", downloads_dir / "mod.pk3")
    with pytest.raises(DoomDeckError, match="checksum mismatch"):
        downloader.download(PAYLOAD_URL, existing, expected_md5="0" * 32)

    assert (planned, unknown, reused) == (downloads_dir / "mod.pk3", downloads_dir / "unknown.pk3", existing)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["existing.pk3"]


# ReleaseSource

REPO = "Youda008/DoomRunner"
PB_REPO = "pa1nki113r/Project_Brutality"
DIGEST = "c" * 64
COMMIT = "d" * 40
WINDOWS_ASSET = ReleaseAsset(
    name="DoomRunner-1.9.2-Windows-recent_x86_64-static_exe.zip",
    url="https://github.com/Youda008/DoomRunner/releases/download/v1.9.2/DoomRunner-1.9.2-Windows-recent_x86_64-static_exe.zip",
    size=1234,
    tag_name="v1.9.2",
    sha256=DIGEST,
)
LINUX_ASSET = ReleaseAsset(
    name="DoomRunner-1.9.2-Linux-x86_64.AppImage",
    url="https://github.com/Youda008/DoomRunner/releases/download/v1.9.2/DoomRunner-1.9.2-Linux-x86_64.AppImage",
    size=4321,
    tag_name="v1.9.2",
)
PB_ASSET = ReleaseAsset(
    name="Project_Brutality.pk3",
    url="https://github.com/pa1nki113r/Project_Brutality/releases/download/v3/Project_Brutality.pk3",
    size=99,
    tag_name="v3",
    sha256=DIGEST,
)


def _asset_payload(asset: ReleaseAsset) -> dict[str, Any]:
    payload: dict[str, Any] = {"name": asset.name, "browser_download_url": asset.url, "size": asset.size}
    if asset.sha256:
        payload["digest"] = f"sha256:{asset.sha256}"
    return payload


def _real_releases(monkeypatch: pytest.MonkeyPatch) -> ReleaseSource:
    responses = {
        f"https://api.github.com/repos/{REPO}/releases/latest": {
            "tag_name": "v1.9.2",
            "assets": [_asset_payload(LINUX_ASSET), _asset_payload(WINDOWS_ASSET)],
        },
        f"https://api.github.com/repos/{PB_REPO}/releases/latest": {"tag_name": "v3", "assets": [_asset_payload(PB_ASSET)]},
        f"https://api.github.com/repos/{REPO}/commits/master": {"sha": COMMIT},
    }

    def request_json(url: str, user_agent: str) -> Any:
        assert user_agent == "test-agent"
        if url not in responses:
            raise DoomDeckError(f"Could not read GitHub metadata from {url}: offline")
        return responses[url]

    monkeypatch.setattr(github_releases, "request_github_json", request_json)
    return GitHubReleaseSource(LOGGER, "test-agent")


def _fake_releases(_monkeypatch: pytest.MonkeyPatch) -> ReleaseSource:
    return FakeReleaseSource(
        windows={REPO: WINDOWS_ASSET},
        linux={REPO: LINUX_ASSET},
        project_brutality=PB_ASSET,
        commits={(REPO, "master"): COMMIT},
    )


@pytest.mark.parametrize("make_releases", [_fake_releases, _real_releases], ids=["fake", "real"])
def test_release_source_selects_assets_and_resolves_commits(
    monkeypatch: pytest.MonkeyPatch, make_releases: Callable[[pytest.MonkeyPatch], ReleaseSource]
) -> None:
    releases = make_releases(monkeypatch)

    assert releases.windows_zip_asset(REPO) == WINDOWS_ASSET
    assert releases.linux_appimage_asset(REPO, prefer_legacy_appimage=False) == LINUX_ASSET
    assert releases.project_brutality_asset(PB_REPO) == PB_ASSET
    assert releases.commit_sha(REPO, "master") == COMMIT
    with pytest.raises(DoomDeckError):
        releases.windows_zip_asset("example/missing")
    with pytest.raises(DoomDeckError):
        releases.commit_sha(REPO, "unknown-branch")


# ModDBSource

WAD_PAGE = "https://www.moddb.com/games/doom/addons/dtwid"
WAD_DOWNLOAD = ModDBDownload(
    title="Doom the Way id Did",
    page_url=WAD_PAGE,
    filename="dtwid.zip",
    download_url="https://www.moddb.com/downloads/mirror/456",
    updated="2026-07-01",
    md5="abcd1234",
)


def _real_moddb(monkeypatch: pytest.MonkeyPatch) -> ModDBSource:
    pages = {
        WAD_PAGE: (
            "<h1>Doom the Way id Did</h1>"
            "<div>Filename:</div><div>dtwid.zip</div>"
            "<div>Updated:</div><div>2026-07-01</div>"
            "<div>MD5 Hash:</div><div>abcd1234</div>"
            '<a href="/addons/start/123">Download now</a>'
        ),
        "https://www.moddb.com/addons/start/123": '<a href="/downloads/mirror/456">Mirror</a>',
    }

    def fetch(url: str, _logger: logging.Logger, *, user_agent: str) -> str:
        assert user_agent == "test-agent"
        if url not in pages:
            raise moddb.urllib.error.URLError("offline")
        return pages[url]

    monkeypatch.setattr(moddb, "fetch_text_url", fetch)
    return ModDBPageSource(LOGGER, "test-agent")


def _fake_moddb(_monkeypatch: pytest.MonkeyPatch) -> ModDBSource:
    return FakeModDBSource(wads={WAD_PAGE: WAD_DOWNLOAD})


@pytest.mark.parametrize("make_moddb", [_fake_moddb, _real_moddb], ids=["fake", "real"])
def test_moddb_source_selects_wad_downloads_and_reports_failures(
    monkeypatch: pytest.MonkeyPatch, make_moddb: Callable[[pytest.MonkeyPatch], ModDBSource]
) -> None:
    source = make_moddb(monkeypatch)

    assert source.wad_download(WAD_PAGE) == WAD_DOWNLOAD
    with pytest.raises(DoomDeckError):
        source.wad_download("https://www.moddb.com/games/doom/addons/missing")
    with pytest.raises(DoomDeckError):
        source.brutal_doom_download("stable")
