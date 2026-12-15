from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

import pytest
from bdd_support import FEATURES_DIR, file_snapshot, managed_dirs, run_install
from fakes import FakeClock
from pytest_bdd import scenario, scenarios, then, when

from doomdeck import cli

FEATURE = str(FEATURES_DIR / "rerun_install.feature")


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Bug: rerunning install rewrites preset-manifest.json with a new generated_at timestamp "
        "although no preset changed"
    ),
)
@scenario(FEATURE, "Rerunning install leaves the preset manifest unchanged")
def test_rerunning_install_leaves_the_preset_manifest_unchanged() -> None:
    pass


scenarios(FEATURE)


def _preset_manifest(context: dict[str, Any]) -> Path:
    return managed_dirs(context).doomrunner_config / "preset-manifest.json"


def _setup_files(context: dict[str, Any]) -> dict[Path, bytes]:
    dirs = managed_dirs(context)
    return file_snapshot(context["steam_root"], dirs.root, exclude=[dirs.logs, _preset_manifest(context)])


@when("the user runs DoomDeck install again a day later")
def user_runs_install_again_a_day_later(bdd_context: dict[str, Any]) -> None:
    bdd_context["setup_files_before"] = _setup_files(bdd_context)
    bdd_context["preset_manifest_before"] = _preset_manifest(bdd_context).read_bytes()
    later = FakeClock(datetime.datetime.now() + datetime.timedelta(days=1))
    bdd_context["monkeypatch"].setattr(cli, "SystemClock", lambda: later)
    run_install(bdd_context)


@then("the rerun changed no files in Steam or the managed folder apart from its log and the preset manifest")
def rerun_changed_no_files(bdd_context: dict[str, Any]) -> None:
    assert _setup_files(bdd_context) == bdd_context["setup_files_before"]


@then("DoomDeck made no backups")
def doomdeck_made_no_backups(bdd_context: dict[str, Any]) -> None:
    assert list(managed_dirs(bdd_context).backups.iterdir()) == []


@then("the preset manifest is unchanged")
def preset_manifest_is_unchanged(bdd_context: dict[str, Any]) -> None:
    assert _preset_manifest(bdd_context).read_bytes() == bdd_context["preset_manifest_before"]
