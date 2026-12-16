from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeSteamLibrary

from doomdeck.application.steam import doomrunner_proton_options_path
from doomdeck.application.validation_steam import validate_steam
from doomdeck.domain.models import Dirs, SteamInfo, ValidationItem, ValidationLevel
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.steam import compat_mapping_key

PASS, WARN, FAIL = ValidationLevel.PASS, ValidationLevel.WARN, ValidationLevel.FAIL
APPID = -1_234_567_890
EXACTLY_ONE = "Exactly one Steam shortcut exists for Windows Doom Runner with expected executable path"
NO_EXTRAS = "No extra DoomDeck preset Steam shortcuts remain"
APPID_AVAILABLE = "Steam shortcut appid is available for Doom Runner Proton mapping"


class SteamSetup:
    def __init__(self, tmp_path: Path) -> None:
        self.dirs = build_dirs(tmp_path / "Doom")
        self.root = tmp_path / "Steam"
        self.config = self.root / "userdata" / "123" / "config"
        self.config.mkdir(parents=True)
        self.shortcuts = self.config / "shortcuts.vdf"
        self.localconfig = self.config / "localconfig.vdf"

    @property
    def exe(self) -> str:
        return f'"{self.dirs.doomrunner / "DoomRunner.exe"}"'

    def write_shortcuts(self, *entries: dict[str, Any]) -> None:
        self.shortcuts.write_text(json.dumps({"shortcuts": {str(index): entry for index, entry in enumerate(entries)}}), encoding="utf-8")

    def doom_runner(self, appid: int | None = APPID, exe: str | None = None) -> dict[str, Any]:
        entry: dict[str, Any] = {"appname": "Doom Runner", "exe": exe or self.exe}
        if appid is not None:
            entry["appid"] = appid
        return entry

    def map_proton(self, *appids: int, path: Path | None = None) -> None:
        mapping = {compat_mapping_key(appid): {"name": "proton_experimental"} for appid in appids}
        (path or self.localconfig).write_text(json.dumps({"compat_tools": mapping}), encoding="utf-8")

    def info(self, **overrides: Any) -> SteamInfo:
        values: dict[str, Any] = {
            "steam_root": None,
            "user_id": "123",
            "shortcuts_vdf": self.shortcuts,
            "library_folders": (),
            "app_install_dir": None,
        }
        values.update(overrides)
        return SteamInfo(**values)

    def validate(self, steam: SteamInfo, *, deck: bool = True, appid: str = "2280") -> list[ValidationItem]:
        items: list[ValidationItem] = []
        validate_steam(items, self.dirs, steam, steam_library=FakeSteamLibrary(), steam_appid=appid, deck=deck)
        return items


@pytest.fixture
def setup(tmp_path: Path) -> SteamSetup:
    return SteamSetup(tmp_path)


def test_without_steam_only_the_detection_is_reported(setup: SteamSetup) -> None:
    items = setup.validate(setup.info(shortcuts_vdf=None))

    assert items == [
        ValidationItem(WARN, "Steam root not detected"),
        ValidationItem(PASS, "Optional Steam DOOM + DOOM II app 2280 not detected"),
        ValidationItem(WARN, "Steam shortcuts.vdf does not exist yet or Steam user was not detected"),
    ]


def test_detected_steam_and_app_are_reported(setup: SteamSetup) -> None:
    app = setup.root / "steamapps" / "common" / "Ultimate Doom"

    items = setup.validate(setup.info(steam_root=setup.root, app_install_dir=app), appid="2300")

    assert items == [
        ValidationItem(PASS, f"Steam root detected: {setup.root}"),
        ValidationItem(PASS, f"Steam app 2300 install detected: {app}"),
        ValidationItem(WARN, "Steam shortcuts.vdf does not exist yet or Steam user was not detected"),
    ]


def test_a_mapped_doom_runner_shortcut_passes(setup: SteamSetup) -> None:
    setup.write_shortcuts({"appname": "Other game", "exe": '"/games/other.exe"'}, setup.doom_runner())
    setup.map_proton(APPID)

    items = setup.validate(setup.info())

    assert items[2:] == [
        ValidationItem(PASS, EXACTLY_ONE),
        ValidationItem(PASS, NO_EXTRAS),
        ValidationItem(PASS, APPID_AVAILABLE),
        ValidationItem(PASS, f"Steam Proton compatibility mapping exists for DoomDeck shortcuts: {setup.localconfig}"),
    ]


def test_an_explicit_localconfig_is_used_for_the_proton_mapping(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner())
    localconfig = setup.root / "elsewhere.vdf"
    setup.map_proton(APPID, path=localconfig)
    setup.map_proton()

    items = setup.validate(setup.info(localconfig_vdf=localconfig))

    assert items[-1] == ValidationItem(PASS, f"Steam Proton compatibility mapping exists for DoomDeck shortcuts: {localconfig}")


def test_an_unmapped_shortcut_warns(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner())
    setup.map_proton(APPID + 1)

    items = setup.validate(setup.info())

    assert items[-1] == ValidationItem(WARN, f"Steam Proton compatibility mapping exists for DoomDeck shortcuts: {setup.localconfig}")


def test_a_malformed_proton_mapping_warns(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner())
    setup.localconfig.write_text(json.dumps({"compat_tools": []}), encoding="utf-8")

    items = setup.validate(setup.info())

    assert items[-1] == ValidationItem(WARN, f"Steam Proton compatibility mapping is missing or malformed: {setup.localconfig}")


def test_a_missing_localconfig_warns(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner())

    items = setup.validate(setup.info())

    assert items[-1] == ValidationItem(WARN, "Steam localconfig.vdf does not exist yet; Proton compatibility mapping cannot be confirmed")


def test_a_missing_explicit_localconfig_warns_even_beside_shortcuts(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner())
    setup.map_proton(APPID)

    items = setup.validate(setup.info(localconfig_vdf=setup.root / "missing.vdf"))

    assert items[-1] == ValidationItem(WARN, "Steam localconfig.vdf does not exist yet; Proton compatibility mapping cannot be confirmed")


def test_a_shortcut_without_an_appid_skips_the_proton_checks(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner(appid=None))
    setup.map_proton(APPID)

    items = setup.validate(setup.info(steam_root=setup.root))

    assert items[2:] == [
        ValidationItem(PASS, EXACTLY_ONE),
        ValidationItem(PASS, NO_EXTRAS),
        ValidationItem(WARN, APPID_AVAILABLE),
    ]


def test_an_appid_of_zero_is_still_available(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner(appid=0))
    setup.map_proton(0)

    items = setup.validate(setup.info())

    assert items[-2:] == [
        ValidationItem(PASS, APPID_AVAILABLE),
        ValidationItem(PASS, f"Steam Proton compatibility mapping exists for DoomDeck shortcuts: {setup.localconfig}"),
    ]


def test_no_doom_runner_shortcut_warns(setup: SteamSetup) -> None:
    setup.write_shortcuts({"appname": "doom runner", "exe": setup.exe, "appid": APPID})
    setup.map_proton(APPID)

    items = setup.validate(setup.info())

    assert items[2:] == [
        ValidationItem(WARN, f"No Doom Runner shortcut found in {setup.shortcuts}"),
        ValidationItem(PASS, NO_EXTRAS),
        ValidationItem(WARN, APPID_AVAILABLE),
    ]


def test_a_doom_runner_shortcut_for_another_executable_warns(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner(exe='"/opt/DoomRunner/DoomRunner.exe"'))
    setup.map_proton(APPID)

    items = setup.validate(setup.info())

    assert items[2:] == [
        ValidationItem(WARN, 'Steam shortcut named Doom Runner exists but exe differs: "/opt/DoomRunner/DoomRunner.exe"'),
        ValidationItem(PASS, NO_EXTRAS),
        ValidationItem(WARN, APPID_AVAILABLE),
    ]


def test_duplicate_doom_runner_shortcuts_fail(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner(), setup.doom_runner(appid=APPID + 1))
    setup.map_proton(APPID)

    items = setup.validate(setup.info())

    assert items[2] == ValidationItem(FAIL, "Multiple Doom Runner Steam shortcuts exist: 2")
    assert items[4:] == [
        ValidationItem(PASS, APPID_AVAILABLE),
        ValidationItem(PASS, f"Steam Proton compatibility mapping exists for DoomDeck shortcuts: {setup.localconfig}"),
    ]


def test_duplicate_doom_runner_shortcuts_with_other_executables_fail(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner(exe='"/a/DoomRunner.exe"'), setup.doom_runner(exe='"/b/DoomRunner.exe"'))

    items = setup.validate(setup.info())

    assert items[2] == ValidationItem(FAIL, "Multiple Doom Runner Steam shortcuts exist: 2")


def test_extra_doomdeck_preset_shortcuts_fail_in_name_order(setup: SteamSetup) -> None:
    setup.write_shortcuts(
        setup.doom_runner(),
        {"appname": "DoomDeck - Zeta", "exe": '"/x"'},
        {"appname": "DoomDeck - Alpha", "exe": '"/y"'},
        {"appname": "DoomDeck-Other", "exe": '"/z"'},
    )

    items = setup.validate(setup.info())

    assert items[3] == ValidationItem(FAIL, f"{NO_EXTRAS}: DoomDeck - Alpha, DoomDeck - Zeta")


def test_unreadable_shortcuts_fail(setup: SteamSetup) -> None:
    setup.shortcuts.write_text(json.dumps({"shortcuts": []}), encoding="utf-8")

    items = setup.validate(setup.info())

    assert items[2:] == [
        ValidationItem(FAIL, "Could not parse shortcuts.vdf: shortcuts.vdf does not contain a top-level shortcuts object"),
    ]


def write_prefix_options(path: Path, dirs: Dirs) -> None:
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"video_options": {"resolution_x": 0, "resolution_y": 0}}), encoding="utf-8")


@pytest.mark.parametrize(("deck", "resolution"), [(True, "Steam Deck resolution"), (False, "valid resolution settings")])
def test_proton_prefix_options_are_validated(setup: SteamSetup, deck: bool, resolution: str) -> None:
    setup.write_shortcuts(setup.doom_runner())
    setup.map_proton(APPID)
    steam = setup.info(steam_root=setup.root)
    options = doomrunner_proton_options_path(steam, APPID)
    assert options is not None
    write_prefix_options(options, setup.dirs)

    items = setup.validate(steam, deck=deck)

    prefix_items = items[6:]
    assert prefix_items[0] == ValidationItem(PASS, f"Doom Runner Proton-prefix options JSON is valid: {options}")
    assert prefix_items[1] == ValidationItem(FAIL, f"Doom Runner Proton-prefix config has usable UZDoom engine: {options}")
    assert prefix_items[-1] == ValidationItem(PASS, f"Doom Runner Proton-prefix config uses {resolution}: {options}")
    assert len(prefix_items) == 6


def test_missing_proton_prefix_options_warn(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner())
    setup.map_proton(APPID)
    steam = setup.info(steam_root=setup.root)

    items = setup.validate(steam)

    assert items[-1] == ValidationItem(WARN, f"Doom Runner Proton-prefix options missing: {doomrunner_proton_options_path(steam, APPID)}")
    assert items[-2] == ValidationItem(PASS, f"Steam Proton compatibility mapping exists for DoomDeck shortcuts: {setup.localconfig}")


def test_without_a_steam_root_the_proton_prefix_is_not_checked(setup: SteamSetup) -> None:
    setup.write_shortcuts(setup.doom_runner())
    setup.map_proton(APPID)

    items = setup.validate(setup.info())

    assert not any("Proton-prefix" in item.message for item in items)
