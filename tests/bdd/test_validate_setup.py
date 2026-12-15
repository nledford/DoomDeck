from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from bdd_support import FEATURES_DIR, STEAM_USER_ID, managed_dirs, steam_shortcuts_path
from pytest_bdd import given, parsers, scenarios, then, when

from doomdeck import cli
from doomdeck.infrastructure.binary_vdf import BinaryVDF
from doomdeck.infrastructure.steam_shortcuts import (
    get_bkv_str,
    load_shortcuts,
    make_shortcut_entry,
    shortcut_entries,
)

scenarios(str(FEATURES_DIR / "validate_setup.feature"))


def _rewrite_doomrunner_shortcut(context: dict[str, Any], key: str | None, exe: Path) -> None:
    """Write a Doom Runner shortcut for `exe` under `key`, or replace the existing one when `key` is None."""
    path = steam_shortcuts_path(context)
    root = load_shortcuts(path)
    shortcuts = shortcut_entries(root)
    if key is None:
        key = next(name for name, value in shortcuts.items() if get_bkv_str(value.value, "appname", "AppName") == "Doom Runner")
    shortcuts[key] = make_shortcut_entry("Doom Runner", exe, exe.parent, tags=["Doom"])
    path.write_bytes(BinaryVDF.dumps(root))


@given("the user's IWADs are removed from the managed folder")
def users_iwads_are_removed(bdd_context: dict[str, Any]) -> None:
    for iwad in managed_dirs(bdd_context).iwads.iterdir():
        iwad.unlink()


@given("Steam's shortcut file is damaged")
def steam_shortcut_file_is_damaged(bdd_context: dict[str, Any]) -> None:
    path = steam_shortcuts_path(bdd_context)
    path.write_bytes(path.read_bytes()[:20])


@given("Steam has a second Doom Runner shortcut")
def steam_has_second_doomrunner_shortcut(bdd_context: dict[str, Any]) -> None:
    _rewrite_doomrunner_shortcut(bdd_context, "1", managed_dirs(bdd_context).doomrunner / "DoomRunner.exe")


@given("the Doom Runner shortcut launches a Doom Runner outside the managed folder")
def doomrunner_shortcut_launches_other_program(bdd_context: dict[str, Any]) -> None:
    _rewrite_doomrunner_shortcut(bdd_context, None, bdd_context["root"].parent / "elsewhere" / "DoomRunner.exe")


@when("the user runs DoomDeck validate")
def user_runs_doomdeck_validate(bdd_context: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    bdd_context["validate_result"] = cli.main(
        [
            "validate",
            "--root",
            str(bdd_context["root"]),
            "--steam-root",
            str(bdd_context["steam_root"]),
            "--steam-user-id",
            STEAM_USER_ID,
        ]
    )
    bdd_context["validation_report"] = capsys.readouterr().out.splitlines()


@then("validation passes")
def validation_passes(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["validate_result"] == 0
    assert not [line for line in bdd_context["validation_report"] if line.startswith("[FAIL]")]


@then("validation fails")
def validation_fails(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["validate_result"] == 1


@then(parsers.parse('the validation report has the failure "{message}"'))
def validation_report_fails_with(bdd_context: dict[str, Any], message: str) -> None:
    assert any(line.startswith("[FAIL]") and message in line for line in bdd_context["validation_report"])


@then(parsers.parse('the validation report has the warning "{message}"'))
def validation_report_warns(bdd_context: dict[str, Any], message: str) -> None:
    assert any(line.startswith("[WARN]") and message in line for line in bdd_context["validation_report"])
