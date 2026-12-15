from __future__ import annotations

import json
import logging

import pytest
from fakes import dry_run_workspace, file_workspace
from fakes import make_doomrunner_manifest as _manifest
from fakes import make_doomrunner_preset as _preset

from doomdeck.application.doomrunner import (
    DoomRunnerLiveConfigSettings,
    doomrunner_options_paths,
    write_doomrunner_live_config,
)
from doomdeck.domain.graphics import GraphicsSettings
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.paths import build_dirs


@pytest.mark.parametrize(("deck", "width", "height"), [(True, 1280, 800), (False, 0, 0)])
def test_doomrunner_live_config_selects_device_resolution(tmp_path, deck, width, height) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    mirror = tmp_path / "mirror" / "options.json"
    write_doomrunner_live_config(
        dirs,
        _manifest(dirs),
        DoomRunnerLiveConfigSettings(deck=deck, extra_options_paths=(mirror,)),
        file_workspace(dirs.backups), logging.getLogger("test"),
        process_detector=lambda _patterns: False,
    )
    for path in (doomrunner_options_paths(dirs)[0], mirror):
        video = json.loads(path.read_text(encoding="utf-8"))["video_options"]
        assert (video["resolution_x"], video["resolution_y"]) == (width, height)


def test_graphics_preserves_each_mirror_until_explicit_apply(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    paths = doomrunner_options_paths(dirs)[:2]
    originals = [
        {"monitor_idx": 1, "resolution_x": 1920, "resolution_y": 1080, "show_fps": True},
        {"monitor_idx": 3, "resolution_x": 2560, "resolution_y": 1440, "custom": "keep"},
    ]
    for path, video in zip(paths, originals):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"video_options": video}), encoding="utf-8")
    graphics = GraphicsSettings("custom", 1600, 900, monitor=2)
    logger = logging.getLogger("test")
    write_doomrunner_live_config(
        dirs, _manifest(dirs), DoomRunnerLiveConfigSettings(graphics=graphics),
        file_workspace(dirs.backups), logger, process_detector=lambda _: False,
    )
    for path, original in zip(paths, originals):
        assert json.loads(path.read_text())["video_options"] == original
    write_doomrunner_live_config(
        dirs, _manifest(dirs), DoomRunnerLiveConfigSettings(graphics=graphics, apply_graphics=True),
        file_workspace(dirs.backups), logger, process_detector=lambda _: False,
    )
    for path, original in zip(paths, originals):
        assert json.loads(path.read_text())["video_options"] == {
            **original, "monitor_idx": 2, "resolution_x": 1600, "resolution_y": 900,
        }
    assert list(dirs.backups.iterdir())


def test_graphics_apply_only_requested_fields(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = doomrunner_options_paths(dirs)[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    video = {"monitor_idx": 3, "resolution_x": 1920, "resolution_y": 1080, "show_fps": True}
    path.write_text(json.dumps({"video_options": video}), encoding="utf-8")
    graphics = GraphicsSettings("custom", 1600, 900, monitor=2)
    logger = logging.getLogger("test")
    write_doomrunner_live_config(
        dirs, _manifest(dirs),
        DoomRunnerLiveConfigSettings(graphics=graphics, apply_graphics=True, graphics_fields=set()),
        file_workspace(dirs.backups), logger, process_detector=lambda _: False,
    )
    assert json.loads(path.read_text())["video_options"] == video
    write_doomrunner_live_config(
        dirs, _manifest(dirs),
        DoomRunnerLiveConfigSettings(graphics=graphics, apply_graphics=True, graphics_fields={"width", "height"}),
        file_workspace(dirs.backups), logger, process_detector=lambda _: False,
    )
    assert json.loads(path.read_text())["video_options"] == {
        **video, "resolution_x": 1600, "resolution_y": 900,
    }


def test_graphics_native_and_dry_run(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = doomrunner_options_paths(dirs)[0]
    graphics = GraphicsSettings("custom", monitor=4)
    logger = logging.getLogger("test")
    settings = DoomRunnerLiveConfigSettings(graphics=graphics)
    write_doomrunner_live_config(dirs, _manifest(dirs), settings, dry_run_workspace(dirs.backups), logger, process_detector=lambda _: False)
    assert not path.exists()
    write_doomrunner_live_config(
        dirs, _manifest(dirs), DoomRunnerLiveConfigSettings(graphics=graphics),
        file_workspace(dirs.backups), logger, process_detector=lambda _: False,
    )
    assert json.loads(path.read_text())["video_options"] == {
        "monitor_idx": 4, "resolution_x": 0, "resolution_y": 0, "show_fps": False,
    }
    before = path.read_text()
    write_doomrunner_live_config(
        dirs, _manifest(dirs),
        DoomRunnerLiveConfigSettings(graphics=GraphicsSettings("deck", 1280, 800), apply_graphics=True),
        dry_run_workspace(dirs.backups), logger, process_detector=lambda _: False,
    )
    assert path.read_text() == before


def test_invalid_options_prevent_all_writes(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    first, invalid = doomrunner_options_paths(dirs)[:2]
    invalid.parent.mkdir(parents=True, exist_ok=True)
    invalid.write_text("{invalid", encoding="utf-8")
    with pytest.raises(DoomDeckError, match="invalid Doom Runner options"):
        write_doomrunner_live_config(
            dirs, _manifest(dirs), DoomRunnerLiveConfigSettings(),
            file_workspace(dirs.backups), logging.getLogger("test"), process_detector=lambda _: False,
        )
    assert not first.exists()
    assert invalid.read_text() == "{invalid"


def test_doomrunner_live_config_refuses_to_write_while_doomrunner_is_running(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")

    with pytest.raises(DoomDeckError, match="Doom Runner appears to be running"):
        write_doomrunner_live_config(
            dirs,
            _manifest(dirs),
            DoomRunnerLiveConfigSettings(),
            file_workspace(dirs.backups), logger,
            process_detector=lambda _patterns: True,
        )


def test_doomrunner_live_config_writes_options_and_preset_directories(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_text("", encoding="utf-8")
    extra_options_path = tmp_path / "compatdata" / "DoomRunner" / "options.json"
    logger = logging.getLogger("test")
    manifest = _manifest(dirs, _preset(dirs, "Brutal Doom", "modern", (dirs.brutal / "brutal-doom.pk3",)))

    write_doomrunner_live_config(
        dirs,
        manifest,
        DoomRunnerLiveConfigSettings(extra_options_paths=(extra_options_path,)),
        file_workspace(dirs.backups), logger,
        process_detector=lambda _patterns: False,
    )

    assert doomrunner_options_paths(dirs)[0].exists()
    assert doomrunner_options_paths(dirs)[1].exists()
    assert doomrunner_options_paths(dirs)[2].exists()
    assert extra_options_path.exists()
    assert (dirs.saves / "brutal_doom").is_dir()
    assert (dirs.screenshots / "brutal_doom").is_dir()
