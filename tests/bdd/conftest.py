"""Shared pytest-bdd fixtures and the steps several DoomDeck features use."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from bdd_support import (
    managed_dirs,
    prepare_installable_tools,
    prepare_steam_library_with_doom,
    run_install,
    scenario_steam,
    shortcut_names,
)
from pytest_bdd import given, then, when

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


@when("the user runs DoomDeck install")
def user_runs_doomdeck_install(bdd_context: dict[str, Any]) -> None:
    run_install(bdd_context)


@when("the user runs DoomDeck install again")
def user_runs_doomdeck_install_again(bdd_context: dict[str, Any]) -> None:
    run_install(bdd_context)


@when("the user changes their UZDoom and Doom Runner graphics settings")
def user_changes_graphics(bdd_context: dict[str, Any]) -> None:
    dirs = managed_dirs(bdd_context)
    ini = dirs.uzdoom_config / "modern" / "uzdoom.ini"
    ini.write_text(ini.read_text() + "vid_defwidth=3440\nvid_defheight=1440\nvid_maxfps=100\n")
    options_path = doomrunner_options_paths(dirs)[0]
    options = json.loads(options_path.read_text())
    options["video_options"].update({"resolution_x": 3440, "resolution_y": 1440, "monitor_idx": 2})
    options_path.write_text(json.dumps(options))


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
