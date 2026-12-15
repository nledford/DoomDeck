"""Refreshing the content groups inside Doom Runner options.json files DoomDeck did not just write."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fakes import FIXED_NOW, file_workspace

from doomdeck.application.doomrunner import doomrunner_options_paths
from doomdeck.application.launchers import refresh_existing_doomrunner_content_groups
from doomdeck.domain.models import Dirs
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.timestamps import second_stamp

LOGGER_NAME = "doomdeck.test.content_groups_refresh"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.content_groups_refresh.workspace")
GROUPS = {"Doom II": [{"name": "Sigil", "path": "C:\\pwads\\SIGIL.WAD"}]}


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def refresh(dirs: Dirs, *extra: Path) -> None:
    refresh_existing_doomrunner_content_groups(
        dirs, GROUPS, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER, extra_options_paths=extra
    )


def write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_each_existing_options_file_is_checked_in_turn(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    _missing, invalid, non_object = doomrunner_options_paths(dirs)
    write(invalid, "{")
    write(non_object, "[]")
    current = write(tmp_path / "current" / "DoomRunner" / "options.json", json.dumps({"content_groups": GROUPS}))
    stale = write(tmp_path / "stale" / "DoomRunner" / "options.json", json.dumps({"theme": "dark"}))

    with caplog.at_level(logging.INFO):
        refresh(dirs, current, stale)

    assert use_case_messages(caplog) == [
        f"Could not refresh Doom Runner content groups in invalid options JSON: {invalid}",
        f"Could not refresh Doom Runner content groups in non-object options JSON: {non_object}",
        f"Doom Runner content groups already current: {current}",
    ]
    assert invalid.read_text(encoding="utf-8") == "{"
    assert non_object.read_text(encoding="utf-8") == "[]"
    assert json.loads(current.read_text(encoding="utf-8")) == {"content_groups": GROUPS}
    assert stale.read_text(encoding="utf-8") == json.dumps({"theme": "dark", "content_groups": GROUPS}, indent=4) + "\n"


def test_refreshed_options_file_is_backed_up_by_location(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    stale = write(tmp_path / "stale" / "DoomRunner" / "options.json", "{}")

    refresh(dirs, stale)

    backup = dirs.backups / f"doomrunner-content-groups-stale.json.{second_stamp(FIXED_NOW)}"
    assert backup.read_text(encoding="utf-8") == "{}"


@pytest.mark.usefixtures("ascii_locale")
def test_options_written_by_doom_runner_are_refreshed_as_utf8_under_any_locale(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    stale = write(tmp_path / "stale" / "DoomRunner" / "options.json", '{"theme": "Café"}')

    refresh(dirs, stale)

    assert json.loads(stale.read_text(encoding="utf-8")) == {"theme": "Café", "content_groups": GROUPS}
