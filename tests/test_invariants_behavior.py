"""Cross-command invariants: --dry-run writes nothing and reinstalling is idempotent."""
from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import socket
import stat
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
from freezegun import freeze_time
from typing_extensions import Self

from doomdeck import cli
from doomdeck.domain.graphics import HardwareInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.binary_vdf import BKV_OBJECT, BinaryVDF
from doomdeck.infrastructure.steam_shortcuts import (
    empty_shortcuts_root,
    get_bkv_str,
    load_shortcuts,
    make_shortcut_entry,
    shortcut_entries,
)

STEAM_USER_ID = "123"
UNRELATED_SHORTCUT = "Unrelated Tool"
WAD_PAGE_URL = "https://www.moddb.com/games/doom/addons/invariant-maps"
WAD_START_URL = "https://www.moddb.com/addons/start/123"
WAD_MIRROR_URL = "https://www.moddb.com/addons/mirror/123/456"
WAD_FINAL_URL = "https://fmt3.dl.dbolical.com/invariant-maps.zip"
SELF_UPDATE_ARCHIVE_URL = "https://example.test/doomdeck.tar.gz"

Snapshot = tuple[dict[str, tuple[str, Any, int]], frozenset[str]]


def snapshot_tree(base: Path) -> Snapshot:
    """Record every file (bytes or link target, plus mode) and every directory under base."""
    files: dict[str, tuple[str, Any, int]] = {}
    directories: set[str] = set()
    for current, dirnames, filenames in os.walk(base, followlinks=False):
        for name in [*dirnames, *filenames]:
            path = Path(current) / name
            rel = path.relative_to(base).as_posix()
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                files[rel] = ("link", os.readlink(path), info.st_mode)
            elif stat.S_ISDIR(info.st_mode):
                directories.add(rel)
            else:
                files[rel] = ("file", path.read_bytes(), info.st_mode)
    return files, frozenset(directories)


def _wad_archive_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("invariant-maps/maps.wad", b"PWAD synthetic map")
        archive.writestr("invariant-maps/readme.txt", b"not a payload")
    return buffer.getvalue()


WAD_ARCHIVE = _wad_archive_bytes()
MODDB_PAGES = {
    WAD_PAGE_URL: (
        "<h2>Invariant Maps</h2><dl><dt>Filename</dt><dd>invariant-maps.zip</dd>"
        "<dt>Updated</dt><dd>Jan 1st, 2026</dd></dl>"
        f'<a href="{WAD_START_URL}">Download now</a>'
    ),
    WAD_START_URL: f'<a href="{WAD_MIRROR_URL}">Mirror</a>',
}


class _FakeDownload:
    def __init__(self, payload: bytes, url: str) -> None:
        self._stream = io.BytesIO(payload)
        self._url = url

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def geturl(self) -> str:
        return self._url


@dataclass
class Sandbox:
    tmp: Path
    root: Path
    steam_root: Path
    inputs: Path
    source_install: Path

    @property
    def shortcuts_vdf(self) -> Path:
        return self.steam_root / "userdata" / STEAM_USER_ID / "config" / "shortcuts.vdf"

    def steam_args(self) -> list[str]:
        return ["--root", str(self.root), "--steam-root", str(self.steam_root), "--steam-user-id", STEAM_USER_ID]

    def install_argv(self) -> list[str]:
        return [
            "install",
            *self.steam_args(),
            "--device",
            "deck",
            "--skip-downloads",
            "--brutal-doom-file",
            str(self.inputs / "brutal-doom.pk3"),
            "--project-brutality-file",
            str(self.inputs / "project-brutality.pk3"),
            "--allow-steam-running",
        ]

    def install_wads_argv(self) -> list[str]:
        return ["install-wads", *self.steam_args(), WAD_PAGE_URL]

    def place_windows_apps(self) -> None:
        """Stand in for the Doom Runner and UZDoom downloads that --skip-downloads reuses."""
        dirs = build_dirs(self.root)
        dirs.doomrunner.mkdir(parents=True, exist_ok=True)
        dirs.uzdoom.mkdir(parents=True, exist_ok=True)
        (dirs.doomrunner / "DoomRunner.exe").write_bytes(b"doomrunner")
        (dirs.uzdoom / "uzdoom.exe").write_bytes(b"uzdoom")

    def populate(self) -> None:
        """Run a real install and WAD install so the managed root holds what a user would have."""
        self.place_windows_apps()
        assert cli.main(self.install_argv()) == 0
        assert cli.main(self.install_wads_argv()) == 0

    def backup_archive(self) -> Path:
        """Create a real backup archive outside the managed root and return its path."""
        assert cli.main(["backup", "--root", str(self.root)]) == 0
        (archive,) = build_dirs(self.root).backups.glob("doom-deck-backup-*.tar.gz")
        moved = self.inputs / archive.name
        shutil.move(str(archive), moved)
        return moved


@pytest.fixture
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sandbox:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for name, sub in [
        ("XDG_CONFIG_HOME", ".config"),
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_CACHE_HOME", ".cache"),
        ("XDG_STATE_HOME", ".local/state"),
    ]:
        monkeypatch.setenv(name, str(home / sub))
    monkeypatch.delenv("DOOMDECK_INSTALL_DIR", raising=False)

    def refuse_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("tests must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse_network)
    monkeypatch.setattr(socket, "create_connection", refuse_network)
    monkeypatch.setattr("doomdeck.application.graphics.detect_hardware", lambda: HardwareInfo())
    monkeypatch.setattr(cli, "detect_steamos", lambda: (True, "SteamOS test fixture"))

    def fake_fetch_text_url(url: str, *_args: object, **_kwargs: object) -> str:
        return MODDB_PAGES[url]

    def fake_open_url(request: Any, policy: Any, timeout: int) -> _FakeDownload:
        assert request.full_url == WAD_MIRROR_URL
        return _FakeDownload(WAD_ARCHIVE, WAD_FINAL_URL)

    monkeypatch.setattr("doomdeck.infrastructure.moddb.fetch_text_url", fake_fetch_text_url)
    monkeypatch.setattr("doomdeck.infrastructure.downloads._open_url", fake_open_url)

    steam_root = tmp_path / "Steam"
    app_dir = steam_root / "steamapps" / "common" / "DOOM + DOOM II"
    (app_dir / "rerelease" / "base").mkdir(parents=True)
    (app_dir / "rerelease" / "base" / "doom2.wad").write_bytes(b"IWAD synthetic doom2")
    (steam_root / "steamapps" / "appmanifest_2280.acf").write_text(
        '"AppState"\n{\n    "appid" "2280"\n    "installdir" "DOOM + DOOM II"\n}\n',
        encoding="utf-8",
    )
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "brutal-doom.pk3").write_bytes(b"PK3 synthetic brutal doom")
    (inputs / "project-brutality.pk3").write_bytes(b"PK3 synthetic project brutality")

    source_install = tmp_path / "doomdeck-source"
    (source_install / "src" / "doomdeck").mkdir(parents=True)
    (source_install / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")

    box = Sandbox(tmp_path, tmp_path / "Doom", steam_root, inputs, source_install)
    box.shortcuts_vdf.parent.mkdir(parents=True)
    root = empty_shortcuts_root()
    shortcut_entries(root)["0"] = make_shortcut_entry(
        UNRELATED_SHORTCUT, Path("/usr/bin/true"), Path("/usr/bin"), tags=["Tools"]
    )
    box.shortcuts_vdf.write_bytes(BinaryVDF.dumps(root))
    return box


@dataclass(frozen=True)
class DryRunCase:
    command: str
    extra_args: Callable[[Sandbox, Path | None], list[str]]
    needs_backup_archive: bool = False
    expected_exit: dict[str, int] | None = None

    def exit_code(self, root_state: str) -> int:
        return (self.expected_exit or {}).get(root_state, 0)


# Without anything installed, install's final validation reports the missing
# managed files as failures, so a preview of a first install exits 1.
FIRST_INSTALL_PREVIEW_EXIT = {"absent": 1}

DRY_RUN_CASES = {
    "install": DryRunCase(
        "install", lambda box, _archive: box.install_argv()[1:], expected_exit=FIRST_INSTALL_PREVIEW_EXIT
    ),
    "install-skip-steam-shortcut": DryRunCase(
        "install",
        lambda box, _archive: [*box.install_argv()[1:], "--skip-steam-shortcut"],
        expected_exit=FIRST_INSTALL_PREVIEW_EXIT,
    ),
    # ModDB pages and the mirror download are served from local fixtures.
    "install-wads": DryRunCase("install-wads", lambda box, _archive: box.install_wads_argv()[1:]),
    "validate": DryRunCase(
        "validate", lambda box, _archive: box.steam_args(), expected_exit={"absent": 1}
    ),
    "backup": DryRunCase(
        "backup",
        lambda box, _archive: ["--root", str(box.root)],
        # Backup refuses to run when the managed root does not exist.
        expected_exit={"absent": 2},
    ),
    "clean": DryRunCase("clean", lambda box, _archive: ["--root", str(box.root)]),
    "clean-yes-delete": DryRunCase("clean", lambda box, _archive: ["--root", str(box.root), "--yes-delete"]),
    "restore": DryRunCase(
        "restore",
        lambda box, archive: ["--root", str(box.root), str(archive)],
        needs_backup_archive=True,
    ),
    # --archive-url skips the GitHub commit lookup, so the preview needs no network.
    "self-update": DryRunCase(
        "self-update",
        lambda box, _archive: ["--install-dir", str(box.source_install), "--archive-url", SELF_UPDATE_ARCHIVE_URL],
    ),
}
ROOT_STATES = ["populated", "absent"]


def test_dry_run_cases_cover_every_subcommand_with_dry_run() -> None:
    parser = cli.build_arg_parser()
    subparsers = next(action for action in parser._actions if action.dest == "command")
    choices = cast(dict[str, argparse.ArgumentParser], subparsers.choices)
    with_dry_run = {
        name
        for name, subparser in choices.items()
        if any("--dry-run" in action.option_strings for action in subparser._actions)
    }
    assert with_dry_run == {case.command for case in DRY_RUN_CASES.values()}


def _run_dry(sandbox: Sandbox, case: DryRunCase, root_state: str) -> tuple[Snapshot, Snapshot, int]:
    if root_state == "populated" or case.needs_backup_archive:
        sandbox.populate()
    archive = sandbox.backup_archive() if case.needs_backup_archive else None
    if root_state == "absent" and sandbox.root.exists():
        shutil.rmtree(sandbox.root)
    before = snapshot_tree(sandbox.tmp)
    result = cli.main([case.command, *case.extra_args(sandbox, archive), "--dry-run"])
    return before, snapshot_tree(sandbox.tmp), result


@pytest.mark.parametrize("root_state", ROOT_STATES)
@pytest.mark.parametrize("case_id", list(DRY_RUN_CASES))
def test_dry_run_writes_nothing(sandbox: Sandbox, case_id: str, root_state: str) -> None:
    before, after, _result = _run_dry(sandbox, DRY_RUN_CASES[case_id], root_state)

    assert after == before


INSTALL_WADS_UNCACHED_PREVIEW_BUG = pytest.mark.xfail(
    strict=True,
    reason=(
        "install-wads --dry-run fails with 'ModDB WAD file should be a .wad/.pk3/.zip' when the archive "
        "is not already in downloads/: install_moddb_wad_archive calls zipfile.is_zipfile on the "
        "never-downloaded path (src/doomdeck/application/moddb_wads.py:123)"
    ),
)


@pytest.mark.parametrize(
    "case_id,root_state",
    [
        pytest.param(
            case_id,
            root_state,
            marks=INSTALL_WADS_UNCACHED_PREVIEW_BUG if (case_id, root_state) == ("install-wads", "absent") else (),
        )
        for case_id in DRY_RUN_CASES
        for root_state in ROOT_STATES
    ],
)
def test_dry_run_exit_status(sandbox: Sandbox, case_id: str, root_state: str) -> None:
    case = DRY_RUN_CASES[case_id]
    _before, _after, result = _run_dry(sandbox, case, root_state)

    assert result == case.exit_code(root_state)


def _doomdeck_shortcut_names(path: Path) -> list[str]:
    entries = shortcut_entries(load_shortcuts(path))
    return [
        get_bkv_str(value.value, "appname", "AppName")
        for value in entries.values()
        if value.type_code == BKV_OBJECT
    ]


def _changed_outside_logs_and_backups(before: Snapshot, after: Snapshot, root: Path, base: Path) -> list[str]:
    ignored = tuple(
        f"{(root / name).relative_to(base).as_posix()}/" for name in ("logs", "backups")
    )
    before_files, before_dirs = before
    after_files, after_dirs = after
    changed = [
        rel
        for rel in sorted(set(before_files) | set(after_files) | set(before_dirs ^ after_dirs))
        if not rel.startswith(ignored) and before_files.get(rel) != after_files.get(rel)
    ]
    return changed


def _backup_entries(root: Path) -> set[str]:
    backups = build_dirs(root).backups
    return {path.relative_to(backups).as_posix() for path in backups.rglob("*")}


BACKUP_STAMP = re.compile(r"\.\d{8}-\d{6}(?:\.\d{3})?$")

# Generated files embed the generation time (preset manifest, content groups, Doom Runner
# options, managed mod metadata), so a rerun at a later second legitimately rewrites them.
# Idempotence means: the same inputs at the same clock reading produce the same files.
# Both runs therefore share one frozen instant; without it the tests pass only when both
# runs land in the same second.
RERUN_INSTANT = "2026-01-02 03:04:05"


def _install_twice(sandbox: Sandbox) -> tuple[Snapshot, Snapshot, set[str]]:
    sandbox.place_windows_apps()
    with freeze_time(RERUN_INSTANT):
        assert cli.main(sandbox.install_argv()) == 0
    first = snapshot_tree(sandbox.tmp)
    backups_after_first = _backup_entries(sandbox.root)

    with freeze_time(RERUN_INSTANT):
        assert cli.main(sandbox.install_argv()) == 0

    return first, snapshot_tree(sandbox.tmp), _backup_entries(sandbox.root) - backups_after_first


def test_reinstall_changes_nothing_outside_logs_and_backups(sandbox: Sandbox) -> None:
    first, second, _new_backups = _install_twice(sandbox)

    assert _changed_outside_logs_and_backups(first, second, sandbox.root, sandbox.tmp) == []
    names = _doomdeck_shortcut_names(sandbox.shortcuts_vdf)
    assert names.count("Doom Runner") == 1
    assert names.count(UNRELATED_SHORTCUT) == 1


def test_reinstall_backups_hold_the_unchanged_content(sandbox: Sandbox) -> None:
    first, second, new_backups = _install_twice(sandbox)

    backups_prefix = f"{build_dirs(sandbox.root).backups.relative_to(sandbox.tmp).as_posix()}/"
    current_by_name: dict[str, set[bytes]] = {}
    for rel, (kind, content, _mode) in first[0].items():
        if kind == "file" and not rel.startswith(backups_prefix):
            current_by_name.setdefault(rel.rsplit("/", 1)[-1], set()).add(content)
    for name in sorted(new_backups):
        label = BACKUP_STAMP.sub("", name)
        backup = second[0][f"{backups_prefix}{name}"][1]
        assert backup in current_by_name.get(label, set()), f"{name} does not match any current {label}"


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Reinstalling backs up files it leaves unchanged: shortcuts.vdf and localconfig.vdf "
        "(src/doomdeck/application/steam.py:117,157), Steam Input profiles "
        "(src/doomdeck/application/steam_input.py:105,112), and --brutal-doom-file/--project-brutality-file "
        "payloads, which install with force=True (src/doomdeck/cli.py:400,501; "
        "src/doomdeck/application/managed_mods.py:100,172)"
    ),
)
def test_reinstall_creates_no_backups_for_unchanged_files(sandbox: Sandbox) -> None:
    _first, _second, new_backups = _install_twice(sandbox)

    assert new_backups == set()


def test_reinstalling_wads_changes_nothing_outside_logs_and_backups(sandbox: Sandbox) -> None:
    with freeze_time(RERUN_INSTANT):
        assert cli.main(sandbox.install_wads_argv()) == 0
    pwad = build_dirs(sandbox.root).pwads / "MAPS.WAD"
    assert pwad.read_bytes() == b"PWAD synthetic map"
    first = snapshot_tree(sandbox.tmp)
    backups_after_first = _backup_entries(sandbox.root)

    with freeze_time(RERUN_INSTANT):
        assert cli.main(sandbox.install_wads_argv()) == 0

    second = snapshot_tree(sandbox.tmp)
    assert _changed_outside_logs_and_backups(first, second, sandbox.root, sandbox.tmp) == []
    assert _backup_entries(sandbox.root) == backups_after_first
