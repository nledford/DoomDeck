"""Adding and updating DoomDeck's Steam shortcuts and their Proton mapping through the SteamLibrary port."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fakes import FIXED_NOW, FakeSteamLibrary, file_workspace

from doomdeck.application.steam import (
    SteamShortcutSettings,
    add_or_update_doomrunner_shortcut,
    add_or_update_steam_compat_mapping,
    add_or_update_steam_shortcut,
    doomrunner_proton_options_path,
    doomrunner_shortcut_proton_options_paths,
)
from doomdeck.domain.models import Dirs, DoomDeckError, SteamInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.timestamps import second_stamp
from doomdeck.infrastructure.steam_library import VdfSteamLibrary
from doomdeck.infrastructure.steam_shortcuts import (
    get_bkv_str,
    load_shortcuts,
    shortcut_entries,
)

LOGGER_NAME = "doomdeck.test.steam"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.steam.workspace")


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def seed_shortcuts(path: Path, *entries: tuple[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    shortcuts = {str(index): {"appname": name, "exe": exe, "appid": -index - 1} for index, (name, exe) in enumerate(entries)}
    path.write_text(json.dumps({"shortcuts": shortcuts}), encoding="utf-8")


def shortcut_names(path: Path) -> list[str]:
    return [entry["appname"] for entry in json.loads(path.read_text(encoding="utf-8"))["shortcuts"].values()]


def update_shortcut(
    tmp_path: Path,
    shortcuts_path: Path,
    settings: SteamShortcutSettings,
    *,
    appname: str = "DoomDeck - Brutal Doom",
    steam_running: bool = False,
) -> int:
    dirs = build_dirs(tmp_path / "Doom")
    return add_or_update_steam_shortcut(
        shortcuts_path,
        appname,
        dirs.uzdoom / "uzdoom.exe",
        dirs.uzdoom,
        settings,
        file_workspace(dirs.backups, WORKSPACE_LOGGER),
        FakeSteamLibrary(),
        LOGGER,
        process_detector=lambda _programs: steam_running,
    )


def test_shortcut_update_checks_for_the_steam_client_and_its_web_helper(tmp_path: Path) -> None:
    asked: list[list[str]] = []
    dirs = build_dirs(tmp_path / "Doom")

    add_or_update_steam_shortcut(
        tmp_path / "shortcuts.vdf",
        "DoomDeck - Brutal Doom",
        dirs.uzdoom / "uzdoom.exe",
        dirs.uzdoom,
        SteamShortcutSettings(dry_run=False),
        file_workspace(dirs.backups, WORKSPACE_LOGGER),
        FakeSteamLibrary(),
        LOGGER,
        process_detector=lambda programs: asked.append(programs) is not None,
    )

    assert asked == [["steam", "steamwebhelper"]]


def test_running_steam_blocks_the_update_with_the_flags_that_get_past_it(tmp_path: Path) -> None:
    with pytest.raises(DoomDeckError) as raised:
        update_shortcut(tmp_path, tmp_path / "shortcuts.vdf", SteamShortcutSettings(dry_run=False), steam_running=True)

    assert str(raised.value) == (
        "Steam appears to be running. Close Steam first, rerun with --shutdown-steam, or use --skip-steam-shortcut."
    )


def test_running_steam_is_allowed_with_a_warning(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    shortcuts_path = tmp_path / "shortcuts.vdf"

    with caplog.at_level(logging.INFO):
        update_shortcut(tmp_path, shortcuts_path, SteamShortcutSettings(dry_run=False, allow_steam_running=True), steam_running=True)

    assert use_case_messages(caplog)[0] == (
        "Steam appears to be running; modifying Steam shortcut and compatibility files anyway "
        "because --allow-steam-running was set"
    )
    assert shortcut_names(shortcuts_path) == ["DoomDeck - Brutal Doom"]


@pytest.mark.parametrize("dry_run", [False, True])
def test_doomrunner_shortcut_shuts_down_running_steam_when_asked(tmp_path: Path, dry_run: bool) -> None:
    shutdowns: list[tuple[logging.Logger, bool]] = []
    dirs = build_dirs(tmp_path / "Doom")

    add_or_update_doomrunner_shortcut(
        tmp_path / "shortcuts.vdf",
        dirs,
        SteamShortcutSettings(dry_run=dry_run, shutdown_steam=True),
        file_workspace(dirs.backups, WORKSPACE_LOGGER),
        FakeSteamLibrary(),
        LOGGER,
        process_detector=lambda _programs: True,
        steam_shutdown=lambda logger, dry: shutdowns.append((logger, dry)),
    )

    assert shutdowns == [(LOGGER, dry_run)]


def test_shortcut_update_logs_the_new_shortcut_and_backs_up_the_file_under_its_steam_name(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    shortcuts_path = tmp_path / "config" / "shortcuts-under-test.vdf"
    seed_shortcuts(shortcuts_path, ("Unrelated Tool", '"/usr/bin/true"'))

    with caplog.at_level(logging.INFO):
        update_shortcut(tmp_path, shortcuts_path, SteamShortcutSettings(dry_run=False))

    assert use_case_messages(caplog) == [f"Add Steam shortcut DoomDeck - Brutal Doom at index 1 in {shortcuts_path}"]
    backups = tmp_path / "Doom" / "backups"
    assert [path.name for path in backups.iterdir()] == [f"shortcuts.vdf.{second_stamp(FIXED_NOW)}"]


def test_shortcut_update_logs_an_existing_shortcut_it_updates(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    shortcuts_path = tmp_path / "shortcuts.vdf"
    seed_shortcuts(shortcuts_path, ("DoomDeck - Brutal Doom", '"/old/uzdoom.exe"'))

    with caplog.at_level(logging.INFO):
        update_shortcut(tmp_path, shortcuts_path, SteamShortcutSettings(dry_run=False))

    assert use_case_messages(caplog) == [f"Update existing Steam shortcut DoomDeck - Brutal Doom in {shortcuts_path}"]


def test_shortcut_update_matches_an_existing_shortcut_by_executable_by_default(tmp_path: Path) -> None:
    shortcuts_path = tmp_path / "shortcuts.vdf"
    exe = build_dirs(tmp_path / "Doom").uzdoom / "uzdoom.exe"
    seed_shortcuts(shortcuts_path, ("Old Name", f'"{exe}"'))

    update_shortcut(tmp_path, shortcuts_path, SteamShortcutSettings(dry_run=False))

    assert shortcut_names(shortcuts_path) == ["DoomDeck - Brutal Doom"]


def test_shortcut_update_can_keep_a_shortcut_with_the_same_executable(tmp_path: Path) -> None:
    shortcuts_path = tmp_path / "shortcuts.vdf"
    exe = build_dirs(tmp_path / "Doom").uzdoom / "uzdoom.exe"
    seed_shortcuts(shortcuts_path, ("DoomDeck - Plain Doom", f'"{exe}"'))
    dirs = build_dirs(tmp_path / "Doom")

    add_or_update_steam_shortcut(
        shortcuts_path,
        "DoomDeck - Brutal Doom",
        exe,
        dirs.uzdoom,
        SteamShortcutSettings(dry_run=False),
        file_workspace(dirs.backups, WORKSPACE_LOGGER),
        FakeSteamLibrary(),
        LOGGER,
        match_exe=False,
        process_detector=lambda _programs: False,
    )

    assert shortcut_names(shortcuts_path) == ["DoomDeck - Plain Doom", "DoomDeck - Brutal Doom"]


def test_preset_shortcut_update_keeps_other_doomdeck_shortcuts_by_default(tmp_path: Path) -> None:
    shortcuts_path = tmp_path / "shortcuts.vdf"
    seed_shortcuts(shortcuts_path, ("Doom Runner", '"/old/DoomRunner.exe"'))

    update_shortcut(tmp_path, shortcuts_path, SteamShortcutSettings(dry_run=False))

    assert shortcut_names(shortcuts_path) == ["Doom Runner", "DoomDeck - Brutal Doom"]


def test_doomrunner_shortcut_update_logs_the_extra_shortcuts_it_removes(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    shortcuts_path = tmp_path / "shortcuts.vdf"
    seed_shortcuts(
        shortcuts_path,
        ("Doom Runner", '"/old/DoomRunner.exe"'),
        ("DoomDeck - Brutal Doom", '"/old/uzdoom.exe"'),
        ("DoomDeck - Plain Doom", '"/old/uzdoom.exe"'),
    )
    dirs = build_dirs(tmp_path / "Doom")

    with caplog.at_level(logging.INFO):
        add_or_update_doomrunner_shortcut(
            shortcuts_path,
            dirs,
            SteamShortcutSettings(dry_run=False),
            file_workspace(dirs.backups, WORKSPACE_LOGGER),
            FakeSteamLibrary(),
            LOGGER,
            process_detector=lambda _programs: False,
        )

    assert use_case_messages(caplog)[-1] == (
        "Remove extra DoomDeck-managed Steam shortcuts: DoomDeck - Brutal Doom, DoomDeck - Plain Doom"
    )


def test_shortcut_update_stores_launch_options(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    shortcuts_path = tmp_path / "shortcuts.vdf"

    add_or_update_steam_shortcut(
        shortcuts_path,
        "DoomDeck - Brutal Doom",
        dirs.uzdoom / "uzdoom.exe",
        dirs.uzdoom,
        SteamShortcutSettings(dry_run=False),
        file_workspace(dirs.backups, WORKSPACE_LOGGER),
        VdfSteamLibrary(),
        LOGGER,
        "-iwad DOOM2.WAD",
        process_detector=lambda _programs: False,
    )

    (entry,) = shortcut_entries(load_shortcuts(shortcuts_path)).values()
    assert get_bkv_str(entry.value, "LaunchOptions") == "-iwad DOOM2.WAD"


def test_proton_mapping_is_logged_and_backed_up_under_its_steam_name(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    shortcuts_path = tmp_path / "config" / "shortcuts.vdf"
    localconfig = shortcuts_path.parent / "localconfig.vdf"
    localconfig.parent.mkdir(parents=True)
    localconfig.write_text("{}", encoding="utf-8")

    with caplog.at_level(logging.INFO):
        appid = update_shortcut(tmp_path, shortcuts_path, SteamShortcutSettings(dry_run=False, proton_compat_tool="proton_10"))

    assert use_case_messages(caplog)[-1] == f"Set Steam compatibility tool for appid {appid} to proton_10 in {localconfig}"
    backups = tmp_path / "Doom" / "backups"
    assert [path.name for path in backups.iterdir()] == [f"localconfig.vdf.{second_stamp(FIXED_NOW)}"]


def steam_with_shortcuts(tmp_path: Path, *entries: tuple[str, str]) -> SteamInfo:
    shortcuts = tmp_path / "Steam" / "userdata" / "123" / "config" / "shortcuts.vdf"
    seed_shortcuts(shortcuts, *entries)
    return SteamInfo(tmp_path / "Steam", "123", shortcuts, (), None)


def managed_exe(dirs: Dirs) -> str:
    return f'"{dirs.doomrunner / "DoomRunner.exe"}"'


class UnreadableSteamLibrary(FakeSteamLibrary):
    def read_shortcuts(self, shortcuts_path: Path) -> tuple:
        raise DoomDeckError(f"cannot parse {shortcuts_path.name}")


def test_unreadable_shortcuts_warn_with_the_reason(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    steam = steam_with_shortcuts(tmp_path)

    with caplog.at_level(logging.INFO):
        paths = doomrunner_shortcut_proton_options_paths(steam, build_dirs(tmp_path / "Doom"), UnreadableSteamLibrary(), LOGGER)

    assert paths == []
    assert use_case_messages(caplog) == [
        "Could not read Steam shortcuts to find Doom Runner's Proton prefix: cannot parse shortcuts.vdf"
    ]


def test_proton_prefix_comes_from_the_doom_runner_shortcut_after_unrelated_ones(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    steam = steam_with_shortcuts(tmp_path, ("Other Launcher", managed_exe(dirs)), ("Doom Runner", managed_exe(dirs)))

    paths = doomrunner_shortcut_proton_options_paths(steam, dirs, FakeSteamLibrary(), LOGGER)

    assert paths == [doomrunner_proton_options_path(steam, -2)]


def test_no_matching_doom_runner_shortcut_is_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    steam = steam_with_shortcuts(tmp_path, ("Other Launcher", managed_exe(dirs)))

    with caplog.at_level(logging.INFO):
        paths = doomrunner_shortcut_proton_options_paths(steam, dirs, FakeSteamLibrary(), LOGGER)

    assert paths == []
    assert use_case_messages(caplog) == [
        (f"No Doom Runner Steam shortcut runs {dirs.doomrunner / 'DoomRunner.exe'} in {steam.shortcuts_vdf}; "
        "skipping its Proton-prefix options")
    ]


def test_proton_mapping_backup_is_named_after_steams_localconfig_file(tmp_path: Path) -> None:
    localconfig = tmp_path / "config" / "localconfig-under-test.vdf"
    localconfig.parent.mkdir(parents=True)
    localconfig.write_text("{}", encoding="utf-8")
    backups = tmp_path / "backups"

    add_or_update_steam_compat_mapping(
        localconfig, 1234, "proton_10", file_workspace(backups, WORKSPACE_LOGGER), FakeSteamLibrary(), LOGGER
    )

    assert [path.name for path in backups.iterdir()] == [f"localconfig.vdf.{second_stamp(FIXED_NOW)}"]
