"""Copying IWADs, add-on WADs, and game companions from game installs into the managed folders."""
from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fakes import FIXED_NOW, file_workspace

from doomdeck.application.wads import (
    copy_addon_wads,
    copy_iwads,
    copy_wads,
    import_game_sources,
)
from doomdeck.domain.models import Dirs, SteamInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.timestamps import second_stamp

LOGGER_NAME = "doomdeck.test.wad_import"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.wad_import.workspace")
NO_STEAM = SteamInfo(None, None, None, (), None)


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def managed(tmp_path: Path) -> Dirs:
    return build_dirs(tmp_path / "managed")


def run_import(tmp_path: Path, steam: SteamInfo, game_dirs: list[Path]) -> Dirs:
    dirs = managed(tmp_path)
    import_game_sources(steam, game_dirs, dirs, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER)
    return dirs


def test_copy_replaces_a_different_file_by_default_after_a_backup(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = managed(tmp_path)
    src = write(tmp_path / "game" / "doom2.wad", b"new")
    dest = write(dirs.iwads / "DOOM2.WAD", b"old")

    with caplog.at_level(logging.INFO):
        copy_wads({"doom2.wad": src}, dirs.iwads, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER, "IWAD")

    assert dest.read_bytes() == b"new"
    assert (dirs.backups / f"DOOM2.WAD.{second_stamp(FIXED_NOW)}").read_bytes() == b"old"
    assert use_case_messages(caplog) == [f"Copy IWAD: {src} -> {dest}"]


def test_copy_skips_identical_and_preserved_files_and_continues(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = managed(tmp_path)
    same = write(tmp_path / "game" / "same.wad", b"same")
    kept = write(tmp_path / "game" / "kept.wad", b"theirs")
    new = write(tmp_path / "game" / "new.wad", b"new")
    write(dirs.pwads / "SAME.WAD", b"same")
    write(dirs.pwads / "KEPT.WAD", b"mine")
    wads = {"same.wad": same, "kept.wad": kept, "new.wad": new}

    with caplog.at_level(logging.INFO):
        copy_addon_wads(wads, dirs, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER)

    assert (dirs.pwads / "KEPT.WAD").read_bytes() == b"mine"
    assert (dirs.pwads / "NEW.WAD").read_bytes() == b"new"
    assert use_case_messages(caplog) == [
        f"add-on WAD already copied: {dirs.pwads / 'SAME.WAD'}",
        f"Preserving existing add-on WAD with same name; skipping copy from {kept}: {dirs.pwads / 'KEPT.WAD'}",
        f"Copy add-on WAD: {new} -> {dirs.pwads / 'NEW.WAD'}",
    ]


def test_iwad_copy_is_reported_as_an_iwad(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = managed(tmp_path)
    src = write(tmp_path / "game" / "doom2.wad", b"doom2")

    with caplog.at_level(logging.INFO):
        copy_iwads({"doom2.wad": src}, dirs, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER)

    assert use_case_messages(caplog) == [f"Copy IWAD: {src} -> {dirs.iwads / 'DOOM2.WAD'}"]


def test_doom_steam_install_supplies_add_ons_and_replaces_changed_doom_iwads(tmp_path: Path) -> None:
    doom = tmp_path / "steam" / "Ultimate Doom"
    write(doom / "doom2.wad", b"new doom2")
    write(doom / "heretic.wad", b"new heretic")
    write(doom / "sigil.wad", b"sigil")
    dirs = managed(tmp_path)
    write(dirs.iwads / "DOOM2.WAD", b"old doom2")
    write(dirs.iwads / "HERETIC.WAD", b"my heretic")

    run_import(tmp_path, SteamInfo(None, None, None, (), doom), [])

    assert (dirs.iwads / "DOOM2.WAD").read_bytes() == b"new doom2"
    assert (dirs.iwads / "HERETIC.WAD").read_bytes() == b"my heretic"
    assert (dirs.pwads / "SIGIL.WAD").read_bytes() == b"sigil"


def test_game_directory_iwads_never_replace_managed_iwads_and_add_ons_are_ignored(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    game = tmp_path / "game"
    write(game / "doom2.wad", b"new doom2")
    write(game / "tnt.wad", b"tnt")
    write(game / "sigil.wad", b"sigil")
    dirs = managed(tmp_path)
    write(dirs.iwads / "DOOM2.WAD", b"old doom2")

    with caplog.at_level(logging.INFO):
        run_import(tmp_path, NO_STEAM, [game])

    assert (dirs.iwads / "DOOM2.WAD").read_bytes() == b"old doom2"
    assert not (dirs.pwads / "SIGIL.WAD").exists()
    assert not any("add-on" in message for message in use_case_messages(caplog))
    assert f"Copy IWAD: {game / 'tnt.wad'} -> {dirs.iwads / 'TNT.WAD'}" in use_case_messages(caplog)


def test_import_skips_repeated_and_missing_sources_and_continues(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    first = tmp_path / "first"
    write(first / "doom2.wad", b"doom2")
    second = tmp_path / "second"
    write(second / "tnt.wad", b"tnt")
    missing = tmp_path / "missing"

    with caplog.at_level(logging.INFO):
        dirs = run_import(tmp_path, NO_STEAM, [first, first / ".", missing, second])

    assert sorted(path.name for path in dirs.iwads.iterdir()) == ["DOOM2.WAD", "TNT.WAD"]
    messages = use_case_messages(caplog)
    assert messages.count(f"Selected IWAD doom2.wad from {first / 'doom2.wad'}") == 1
    assert f"Game data directory not found: {missing}" in messages
    assert not any(message.startswith("No supported") for message in messages)


def test_import_warns_about_each_source_without_iwads_and_when_none_had_any(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    with caplog.at_level(logging.INFO):
        run_import(tmp_path, NO_STEAM, [empty])

    assert use_case_messages(caplog) == [
        f"No supported IWADs found under {empty}",
        "No supported game IWADs found in Steam or supplied game directories.",
    ]


def test_iwads_found_earlier_still_count_after_a_source_without_any(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    game = tmp_path / "game"
    write(game / "doom2.wad", b"doom2")
    empty = tmp_path / "empty"
    empty.mkdir()

    with caplog.at_level(logging.INFO):
        run_import(tmp_path, NO_STEAM, [game, empty])

    assert "No supported game IWADs found in Steam or supplied game directories." not in use_case_messages(caplog)


def test_strife_expansion_alone_supplies_its_voices(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    game = tmp_path / "strife"
    write(game / "sve.wad", b"sve")
    voices = write(game / "VOICES.wad", b"voices")

    with caplog.at_level(logging.INFO):
        dirs = run_import(tmp_path, NO_STEAM, [game])

    assert (dirs.iwads / "VOICES.WAD").read_bytes() == b"voices"
    assert f"Copy game companion: {voices} -> {dirs.iwads / 'VOICES.WAD'}" in use_case_messages(caplog)


def test_strife_without_voices_is_reported(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    game = tmp_path / "strife"
    write(game / "strife1.wad", b"strife")

    with caplog.at_level(logging.INFO):
        run_import(tmp_path, NO_STEAM, [game])

    assert use_case_messages(caplog)[-1] == "No Strife voices.wad found alongside the selected IWADs"
