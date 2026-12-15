"""Writing Doom Runner's options.json copies next to existing ones, and the defaults they select."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fakes import FIXED_NOW, file_workspace
from fakes import make_doomrunner_manifest as manifest

from doomdeck.application.doomrunner import (
    DoomRunnerLiveConfigSettings,
    choose_doomrunner_default_iwad,
    choose_doomrunner_selected_preset,
    doomrunner_options_paths,
    ensure_doomrunner_not_running,
    launcher_slug,
    write_doomrunner_live_config,
)
from doomdeck.domain.graphics import GraphicsSettings
from doomdeck.domain.models import Dirs, DoomDeckError
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.timestamps import second_stamp

LOGGER_NAME = "doomdeck.test.doomrunner_options"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.doomrunner_options.workspace")


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def write_options(dirs: Dirs, settings: DoomRunnerLiveConfigSettings) -> None:
    write_doomrunner_live_config(
        dirs,
        manifest(dirs),
        settings,
        file_workspace(dirs.backups, WORKSPACE_LOGGER),
        LOGGER,
        process_detector=lambda _programs: False,
    )


def test_launcher_slug_keeps_letters_at_both_ends() -> None:
    assert launcher_slug("Xmas: Doom X") == "Xmas_Doom_X"
    assert launcher_slug("  Doom!  ") == "Doom"


def test_default_iwad_falls_back_to_the_first_entry_without_doom_ii(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    entries = [{"name": "TNT", "path": "C:\\tnt.wad"}, {"name": "Plutonia", "path": "C:\\plutonia.wad"}]

    assert choose_doomrunner_default_iwad(entries, dirs) == "C:\\tnt.wad"
    assert choose_doomrunner_default_iwad([], dirs) == ""


@pytest.mark.parametrize(
    ("names", "selected"),
    [
        (["Vanilla Doom", "UZDoom"], "UZDoom"),
        (["Custom", "Vanilla Doom"], "Vanilla Doom"),
        (["Custom", "Other"], "Custom"),
        ([], ""),
    ],
)
def test_selected_preset_follows_the_preference_order(names: list[str], selected: str) -> None:
    assert choose_doomrunner_selected_preset([{"name": name} for name in names]) == selected


def test_running_doom_runner_is_checked_by_both_program_names() -> None:
    asked: list[list[str]] = []

    ensure_doomrunner_not_running(lambda programs: asked.append(programs) is not None)

    assert asked == [["DoomRunner.exe", "DoomRunner"]]


def test_running_doom_runner_blocks_the_rewrite() -> None:
    with pytest.raises(DoomDeckError) as raised:
        ensure_doomrunner_not_running(lambda _programs: True)

    assert str(raised.value) == "Doom Runner appears to be running. Close it before rewriting options.json."


def test_skipping_options_is_reported(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    with caplog.at_level(logging.INFO):
        write_options(dirs, DoomRunnerLiveConfigSettings(skip=True))

    assert use_case_messages(caplog) == ["Skipping Doom Runner generated options.json copies"]
    assert not any(path.exists() for path in doomrunner_options_paths(dirs))


@pytest.mark.parametrize("content", ["[]", '{"video_options": 5}'])
def test_options_file_of_the_wrong_shape_is_left_alone(tmp_path: Path, content: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = doomrunner_options_paths(dirs)[0]
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")

    with pytest.raises(DoomDeckError) as raised:
        write_options(dirs, DoomRunnerLiveConfigSettings())

    assert str(raised.value) == f"Cannot safely update invalid Doom Runner options: {path}"
    assert path.read_text(encoding="utf-8") == content


def test_options_file_without_video_options_gets_the_generated_ones(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = doomrunner_options_paths(dirs)[0]
    path.parent.mkdir(parents=True)
    path.write_text("{}", encoding="utf-8")

    write_options(dirs, DoomRunnerLiveConfigSettings())

    video = json.loads(path.read_text(encoding="utf-8"))["video_options"]
    assert (video["resolution_x"], video["resolution_y"]) == (1280, 800)


def test_new_options_files_take_every_graphics_field(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    graphics = GraphicsSettings("custom", 1600, 900, monitor=2)

    write_options(dirs, DoomRunnerLiveConfigSettings(graphics=graphics, graphics_fields={"width"}))

    video = json.loads(doomrunner_options_paths(dirs)[0].read_text(encoding="utf-8"))["video_options"]
    assert (video["monitor_idx"], video["resolution_x"], video["resolution_y"]) == (2, 1600, 900)


def test_current_copies_are_reported_and_changed_ones_backed_up_by_location(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    write_options(dirs, DoomRunnerLiveConfigSettings())
    current, changed, third = doomrunner_options_paths(dirs)
    changed.write_text("{}", encoding="utf-8")

    with caplog.at_level(logging.INFO):
        write_options(dirs, DoomRunnerLiveConfigSettings())

    assert changed.read_text(encoding="utf-8") == current.read_text(encoding="utf-8")
    assert use_case_messages(caplog) == [
        f"Doom Runner generated options already current: {current}",
        f"Doom Runner generated options already current: {third}",
    ]
    backup = dirs.backups / f"doomrunner-options-{changed.parent.parent.name}.json.{second_stamp(FIXED_NOW)}"
    assert backup.read_text(encoding="utf-8") == "{}"


@pytest.mark.usefixtures("ascii_locale")
def test_options_written_by_doom_runner_are_read_as_utf8_under_any_locale(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = doomrunner_options_paths(dirs)[0]
    path.parent.mkdir(parents=True)
    path.write_text('{"video_options": {"show_fps": true}, "theme": "Café"}', encoding="utf-8")

    write_options(dirs, DoomRunnerLiveConfigSettings())

    assert json.loads(path.read_text(encoding="utf-8"))["video_options"]["show_fps"] is True
