"""Shared pytest-bdd fixtures and the steps several DoomDeck features use."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from bdd_support import (
    USER_UZDOOM_SETTINGS,
    managed_dirs,
    prepare_installable_tools,
    prepare_steam_library_with_doom,
    run_install,
    scenario_steam,
    shortcut_names,
)
from pytest_bdd import given, parsers, then, when

from doomdeck import cli
from doomdeck.application.doomrunner import doomrunner_options_paths
from doomdeck.application.steam_input import steam_input_profile_path
from doomdeck.domain.graphics import HardwareInfo


@pytest.fixture
def bdd_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr("doomdeck.application.graphics.detect_hardware", lambda: HardwareInfo())
    return {
        "root": tmp_path / "Doom",
        "steam_root": tmp_path / "Steam",
        "monkeypatch": monkeypatch,
    }


@given("a Steam user has DOOM + DOOM II installed")
def steam_user_has_doom_installed(bdd_context: dict[str, Any]) -> None:
    prepare_steam_library_with_doom(bdd_context)


@given("DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom")
def doomdeck_can_install_tools_and_brutal_doom(bdd_context: dict[str, Any]) -> None:
    prepare_installable_tools(bdd_context)


@given("the user has installed DoomDeck on a Steam Deck")
def user_has_installed_doomdeck_on_deck(bdd_context: dict[str, Any]) -> None:
    prepare_steam_library_with_doom(bdd_context)
    prepare_installable_tools(bdd_context)
    run_install(bdd_context)


@given("the user has a managed folder with an IWAD and their UZDoom settings")
def user_has_managed_folder_with_iwad_and_settings(bdd_context: dict[str, Any]) -> None:
    dirs = managed_dirs(bdd_context)
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"user iwad")
    ini = dirs.uzdoom_config / "modern" / "uzdoom.ini"
    ini.parent.mkdir(parents=True)
    ini.write_text(USER_UZDOOM_SETTINGS, encoding="utf-8")


@given("the user has no managed folder")
def user_has_no_managed_folder(bdd_context: dict[str, Any]) -> None:
    assert not bdd_context["root"].exists()


@when("the user runs DoomDeck install")
def user_runs_doomdeck_install(bdd_context: dict[str, Any]) -> None:
    run_install(bdd_context)


@when("the user runs DoomDeck install again")
def user_runs_doomdeck_install_again(bdd_context: dict[str, Any]) -> None:
    run_install(bdd_context)


@given("the user changes their UZDoom and Doom Runner graphics settings")
@when("the user changes their UZDoom and Doom Runner graphics settings")
def user_changes_graphics(bdd_context: dict[str, Any]) -> None:
    dirs = managed_dirs(bdd_context)
    ini = dirs.uzdoom_config / "modern" / "uzdoom.ini"
    ini.write_text(ini.read_text() + "vid_defwidth=3440\nvid_defheight=1440\nvid_maxfps=100\n")
    options_path = doomrunner_options_paths(dirs)[0]
    options = json.loads(options_path.read_text())
    options["video_options"].update({"resolution_x": 3440, "resolution_y": 1440, "monitor_idx": 2})
    options_path.write_text(json.dumps(options))


@when("the user restores the backup archive")
def user_restores_backup_archive(bdd_context: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    bdd_context["restore_result"] = cli.main(["restore", "--root", str(bdd_context["root"]), str(bdd_context["backup_archive"])])
    bdd_context["restore_errors"] = capsys.readouterr().err


@then(parsers.parse('DoomDeck reports "{message}"'))
def doomdeck_reports(bdd_context: dict[str, Any], message: str) -> None:
    assert message in bdd_context["stderr"]


@then(parsers.parse('DoomDeck stops with the error "{message}"'))
def doomdeck_stops_with_error(bdd_context: dict[str, Any], message: str) -> None:
    assert bdd_context["exit_code"] == 2
    assert f"ERROR: {message}" in bdd_context["stderr"]


@then("there is still no managed folder")
def there_is_still_no_managed_folder(bdd_context: dict[str, Any]) -> None:
    assert not bdd_context["root"].exists()


@then("no backup archive is written")
def no_backup_archive_is_written(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"]
    assert list(root.parent.rglob("*.tar.gz")) == []


@then("Steam has exactly one Doom Runner shortcut")
@then("Steam still has exactly one Doom Runner shortcut")
def steam_has_one_doomrunner_shortcut(bdd_context: dict[str, Any]) -> None:
    assert shortcut_names(bdd_context).count("Doom Runner") == 1


@then("Steam has a DoomDeck Steam Input profile for the Doom Runner shortcut")
def steam_has_doomdeck_steam_input_profile(bdd_context: dict[str, Any]) -> None:
    profile_path = steam_input_profile_path(scenario_steam(bdd_context))
    assert profile_path is not None
    text = profile_path.read_text(encoding="utf-8")
    assert "DoomDeck Hybrid KB/M" in text
    assert "gyro active" not in text.lower()


@then("the managed folder has the user's IWAD and UZDoom settings")
def managed_folder_has_user_iwad_and_settings(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["restore_result"] == 0
    dirs = managed_dirs(bdd_context)
    assert (dirs.iwads / "DOOM2.WAD").read_bytes() == b"user iwad"
    assert (dirs.uzdoom_config / "modern" / "uzdoom.ini").read_text(encoding="utf-8") == USER_UZDOOM_SETTINGS
