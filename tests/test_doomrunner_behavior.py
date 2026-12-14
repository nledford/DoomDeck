from __future__ import annotations

import dataclasses
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from doomdeck.application.doomrunner import (
    DoomRunnerLiveConfigSettings,
    build_doomrunner_iwad_entries,
    build_doomrunner_options,
    build_doomrunner_options_model,
    build_doomrunner_preset,
    choose_doomrunner_default_iwad,
    choose_doomrunner_selected_preset,
    doomrunner_options_paths,
    doomrunner_quote_arg,
    launcher_slug,
    write_doomrunner_live_config,
)
from doomdeck.application.presets import build_preset_manifest_model
from doomdeck.application.proton import build_uzdoom_launch_options, proton_windows_path
from doomdeck.domain.doomrunner import (
    DoomRunnerEngine,
    DoomRunnerIWAD,
    DoomRunnerMod,
    DoomRunnerOptions,
    DoomRunnerPreset,
    DoomRunnerPresetPaths,
)
from doomdeck.domain.graphics import GraphicsSettings
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.presets import EngineSpec, Preset, PresetManifest


@pytest.mark.parametrize("with_doom", [False, True])
def test_game_presets_and_doomrunner_launch_data(tmp_path: Path, with_doom: bool) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    games = [
        ("heretic", "Heretic", "HERETIC.WAD"),
        ("hexen", "Hexen", "HEXEN.WAD"),
        ("strife", "Strife", "STRIFE1.WAD"),
        ("chex", "Chex Quest", "CHEX.WAD"),
        ("chex3", "Chex Quest 3", "CHEX3.WAD"),
    ]
    for _, _, filename in games:
        (dirs.iwads / filename).write_text("", encoding="utf-8")
    if with_doom:
        (dirs.iwads / "DOOM2.WAD").write_text("", encoding="utf-8")
    brutal = tmp_path / "brutal.pk3"
    project = tmp_path / "project.pk3"
    brutal.write_text("", encoding="utf-8")
    project.write_text("", encoding="utf-8")

    manifest = build_preset_manifest_model(dirs, brutal, project)
    presets = {preset.name: preset for preset in manifest.presets}
    options = build_doomrunner_options(dirs, manifest)
    runner_presets = {preset["name"]: preset for preset in options["presets"]}
    runner_iwads = {entry["path"] for entry in options["IWADs"]["IWAD_list"]}

    assert {proton_windows_path(dirs.iwads / filename) for _, _, filename in games} <= runner_iwads
    assert set(presets) == {name for _, name, _ in games} | (
        {"Vanilla Doom", "UZDoom", "Brutal Doom", "Project Brutality"} if with_doom else set()
    )
    assert len({presets[name].launcher for _, name, _ in games}) == len(games)
    for game_id, name, filename in games:
        preset = presets[name]
        profile = dirs.uzdoom_config / game_id
        assert preset.engine == "UZDoom"
        assert preset.iwad == dirs.iwads / filename
        assert preset.files == ()
        assert preset.config == profile / "uzdoom.ini"
        assert preset.autoexec == profile / "autoexec.cfg"
        assert preset.launcher == dirs.launchers / f"{game_id}.sh"
        runner = runner_presets[name]
        assert runner["selected_engine"] == "doomdeck-uzdoom"
        assert runner["selected_IWAD"] == proton_windows_path(preset.iwad)
        assert runner["mods"] == []
        assert runner["alternative_paths"]["config_dir"] == proton_windows_path(profile)
        assert f'-config "{proton_windows_path(preset.config)}"' in runner["additional_args"]
        assert f'+exec "{proton_windows_path(preset.autoexec)}"' in runner["additional_args"]


@pytest.mark.parametrize(
    ("game_id", "name", "filename"),
    [
        ("freedoom1", "Freedoom: Phase 1", "FREEDOOM1.WAD"),
        ("freedoom2", "Freedoom: Phase 2", "FREEDOOM2.WAD"),
        ("freedm", "FreeDM", "FREEDM.WAD"),
    ],
)
def test_freedoom_presets_use_classic_profile(tmp_path: Path, game_id: str, name: str, filename: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    iwad = dirs.iwads / filename
    iwad.touch()

    manifest = build_preset_manifest_model(dirs, None, None)
    preset = next(preset for preset in manifest.presets if preset.name == name)
    assert preset.iwad == iwad
    assert preset.files == ()
    assert preset.config == dirs.uzdoom_config / "classic" / "uzdoom.ini"
    assert preset.autoexec == dirs.uzdoom_config / "classic" / "autoexec.cfg"
    assert preset.launcher == dirs.launchers / f"{game_id}.sh"
    runner = next(p for p in build_doomrunner_options(dirs, manifest)["presets"] if p["name"] == name)
    assert runner["selected_IWAD"] == proton_windows_path(iwad)
    assert runner["mods"] == []
    assert runner["alternative_paths"]["config_dir"] == proton_windows_path(dirs.uzdoom_config / "classic")


def test_freedoom_games_have_distinct_presets_when_installed_together(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    for filename in ("freedoom1.wad", "freedoom2.wad", "freedm.wad"):
        (dirs.iwads / filename).touch()
    manifest = build_preset_manifest_model(dirs, None, None)
    presets = {preset.name: preset for preset in manifest.presets}
    names = ("Freedoom: Phase 1", "Freedoom: Phase 2", "FreeDM")
    assert len({presets[name].iwad for name in names}) == 3
    assert len({presets[name].launcher for name in names}) == 3
    assert len({presets[name].config for name in names}) == 1


@pytest.mark.parametrize(
    ("name", "expansion", "base", "profile"),
    [
        ("Hexen: Deathkings of the Dark Citadel", "HEXDD.WAD", "HEXEN.WAD", "hexen"),
        ("Strife: Veteran Edition", "SVE.WAD", "STRIFE1.WAD", "strife"),
    ],
)
@pytest.mark.parametrize(("has_expansion", "has_base"), [(False, False), (False, True), (True, False), (True, True)])
def test_expansion_preset_requires_both_iwads(
    tmp_path: Path, name: str, expansion: str, base: str, profile: str, has_expansion: bool, has_base: bool,
) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    if has_expansion:
        (dirs.iwads / expansion).touch()
    if has_base:
        (dirs.iwads / base).touch()

    manifest = build_preset_manifest_model(dirs, None, None)
    presets = {preset.name: preset for preset in manifest.presets}
    assert (name in presets) is (has_expansion and has_base)
    if not (has_expansion and has_base):
        return

    preset = presets[name]
    base_preset = next(p for p in manifest.presets if p.iwad == dirs.iwads / base)
    assert preset.iwad == dirs.iwads / expansion
    assert preset.files == ()
    assert preset.config == base_preset.config == dirs.uzdoom_config / profile / "uzdoom.ini"
    assert preset.autoexec == base_preset.autoexec
    runner = next(p for p in build_doomrunner_options(dirs, manifest)["presets"] if p["name"] == name)
    assert runner["selected_IWAD"] == proton_windows_path(preset.iwad)
    assert runner["mods"] == []
    assert "-file" not in runner["additional_args"]
    assert runner["alternative_paths"]["config_dir"] == proton_windows_path(dirs.uzdoom_config / profile)
    launch = build_uzdoom_launch_options(preset.as_json_object())
    assert f'-iwad "{proton_windows_path(preset.iwad)}"' in launch
    assert "-file" not in launch


def test_game_preset_and_iwad_list_use_existing_case_variant(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    iwad = dirs.iwads / "heretic.wad"
    iwad.write_text("", encoding="utf-8")

    manifest = build_preset_manifest_model(dirs, None, None)
    assert next(preset for preset in manifest.presets if preset.name == "Heretic").iwad == iwad
    assert proton_windows_path(iwad) in {entry["path"] for entry in build_doomrunner_iwad_entries(dirs)}


def test_doomrunner_options_are_written_to_windows_portable_path_first(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    assert doomrunner_options_paths(dirs) == [
        dirs.doomrunner / "options.json",
        dirs.xdg_data / "DoomRunner" / "options.json",
        dirs.xdg_config / "DoomRunner" / "options.json",
    ]


def test_doomrunner_iwad_entries_use_display_names_and_prefer_doom2(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM.WAD").write_text("", encoding="utf-8")
    (dirs.iwads / "DOOM2.WAD").write_text("", encoding="utf-8")

    entries = build_doomrunner_iwad_entries(dirs)

    assert entries == [
        {"name": "The Ultimate Doom", "path": proton_windows_path(dirs.iwads / "DOOM.WAD")},
        {"name": "Doom II: Hell on Earth", "path": proton_windows_path(dirs.iwads / "DOOM2.WAD")},
    ]
    assert choose_doomrunner_default_iwad(entries, dirs) == proton_windows_path(dirs.iwads / "DOOM2.WAD")


def test_doomrunner_preset_builds_mod_list_and_quoted_launcher_arguments(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    preset = {
        "name": "Project Brutality",
        "iwad": str(dirs.iwads / "DOOM2.WAD"),
        "files": [str(dirs.project_brutality / "project-brutality.pk3")],
        "config": str(dirs.uzdoom_config / "modern config" / "uzdoom.ini"),
        "autoexec": str(dirs.uzdoom_config / "modern config" / "autoexec.cfg"),
    }

    built = build_doomrunner_preset(dirs, preset)

    assert launcher_slug("Project Brutality!") == "Project_Brutality"
    assert doomrunner_quote_arg(Path('/tmp/quoted "path".cfg')) == '"/tmp/quoted \\"path\\".cfg"'
    assert built["selected_engine"] == "doomdeck-uzdoom"
    assert built["mods"] == [{"path": proton_windows_path(dirs.project_brutality / "project-brutality.pk3"), "checked": True}]
    assert built["alternative_paths"]["save_dir"] == proton_windows_path(dirs.saves / "project_brutality")
    assert f'-config "{proton_windows_path(dirs.uzdoom_config / "modern config" / "uzdoom.ini")}"' in built["additional_args"]
    assert f'+exec "{proton_windows_path(dirs.uzdoom_config / "modern config" / "autoexec.cfg")}"' in built["additional_args"]
    assert "-savedir" not in built["additional_args"]


def test_doomrunner_preset_keeps_raw_wad_paths_for_launching(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    wad_path = dirs.pwads / "DTWID.wad"
    preset = {
        "name": "Custom WAD",
        "iwad": str(dirs.iwads / "DOOM2.WAD"),
        "files": [str(wad_path)],
        "config": str(dirs.uzdoom_config / "classic" / "uzdoom.ini"),
        "autoexec": str(dirs.uzdoom_config / "classic" / "autoexec.cfg"),
    }

    built = build_doomrunner_preset(dirs, preset)

    assert built["mods"] == [{"path": proton_windows_path(wad_path), "checked": True}]
    assert "Doom The Way ID Did" not in str(built)


def test_doomrunner_options_select_highest_value_available_preset(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    dirs.brutal.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_text("", encoding="utf-8")
    (dirs.brutal / "brutal-doom.pk3").write_text("", encoding="utf-8")
    manifest = {
        "presets": [
            {
                "name": "Vanilla Doom",
                "iwad": str(dirs.iwads / "DOOM2.WAD"),
                "files": [],
                "config": str(dirs.uzdoom_config / "classic" / "uzdoom.ini"),
                "autoexec": str(dirs.uzdoom_config / "classic" / "autoexec.cfg"),
            },
            {
                "name": "Brutal Doom",
                "iwad": str(dirs.iwads / "DOOM2.WAD"),
                "files": [str(dirs.brutal / "brutal-doom.pk3")],
                "config": str(dirs.uzdoom_config / "modern" / "uzdoom.ini"),
                "autoexec": str(dirs.uzdoom_config / "modern" / "autoexec.cfg"),
            },
        ]
    }

    options = build_doomrunner_options(dirs, manifest)

    assert choose_doomrunner_selected_preset(options["presets"]) == "Brutal Doom"
    assert options["selected_preset"] == "Brutal Doom"
    assert options["engines"]["default_engine"] == "doomdeck-uzdoom"
    assert options["IWADs"]["default_iwad"] == proton_windows_path(dirs.iwads / "DOOM2.WAD")
    assert options["engines"]["engine_list"][0]["path"] == proton_windows_path(dirs.uzdoom / "uzdoom.exe")
    assert options["content_groups"] == manifest.get("content_groups", {})
    assert options["video_options"]["resolution_x"] == 1280
    assert options["video_options"]["resolution_y"] == 800


@pytest.mark.parametrize(("deck", "width", "height"), [(True, 1280, 800), (False, 0, 0)])
def test_doomrunner_live_config_selects_device_resolution(tmp_path, deck, width, height) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    mirror = tmp_path / "mirror" / "options.json"
    write_doomrunner_live_config(
        dirs,
        {"presets": []},
        DoomRunnerLiveConfigSettings(dry_run=False, deck=deck, extra_options_paths=(mirror,)),
        logging.getLogger("test"),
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
        dirs, {"presets": []}, DoomRunnerLiveConfigSettings(False, graphics=graphics),
        logger, process_detector=lambda _: False,
    )
    for path, original in zip(paths, originals):
        assert json.loads(path.read_text())["video_options"] == original
    write_doomrunner_live_config(
        dirs, {"presets": []}, DoomRunnerLiveConfigSettings(False, graphics=graphics, apply_graphics=True),
        logger, process_detector=lambda _: False,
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
        dirs, {"presets": []},
        DoomRunnerLiveConfigSettings(False, graphics=graphics, apply_graphics=True, graphics_fields=set()),
        logger, process_detector=lambda _: False,
    )
    assert json.loads(path.read_text())["video_options"] == video
    write_doomrunner_live_config(
        dirs, {"presets": []},
        DoomRunnerLiveConfigSettings(False, graphics=graphics, apply_graphics=True, graphics_fields={"width", "height"}),
        logger, process_detector=lambda _: False,
    )
    assert json.loads(path.read_text())["video_options"] == {
        **video, "resolution_x": 1600, "resolution_y": 900,
    }


def test_graphics_native_and_dry_run(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = doomrunner_options_paths(dirs)[0]
    graphics = GraphicsSettings("custom", monitor=4)
    logger = logging.getLogger("test")
    settings = DoomRunnerLiveConfigSettings(True, graphics=graphics)
    write_doomrunner_live_config(dirs, {"presets": []}, settings, logger, process_detector=lambda _: False)
    assert not path.exists()
    write_doomrunner_live_config(
        dirs, {"presets": []}, DoomRunnerLiveConfigSettings(False, graphics=graphics),
        logger, process_detector=lambda _: False,
    )
    assert json.loads(path.read_text())["video_options"] == {
        "monitor_idx": 4, "resolution_x": 0, "resolution_y": 0, "show_fps": False,
    }
    before = path.read_text()
    write_doomrunner_live_config(
        dirs, {"presets": []},
        DoomRunnerLiveConfigSettings(True, graphics=GraphicsSettings("deck", 1280, 800), apply_graphics=True),
        logger, process_detector=lambda _: False,
    )
    assert path.read_text() == before


def test_invalid_options_prevent_all_writes(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    first, invalid = doomrunner_options_paths(dirs)[:2]
    invalid.parent.mkdir(parents=True, exist_ok=True)
    invalid.write_text("{invalid", encoding="utf-8")
    with pytest.raises(DoomDeckError, match="invalid Doom Runner options"):
        write_doomrunner_live_config(
            dirs, {"presets": []}, DoomRunnerLiveConfigSettings(False),
            logging.getLogger("test"), process_detector=lambda _: False,
        )
    assert not first.exists()
    assert invalid.read_text() == "{invalid"


def _doomrunner_options_model() -> DoomRunnerOptions:
    return DoomRunnerOptions(
        version="1.9.2",
        engine=DoomRunnerEngine(
            id="doomdeck-uzdoom",
            name="UZDoom",
            path="Z:/doom/source-ports/uzdoom/uzdoom.exe",
            config_dir="Z:/doom/configs/uzdoom",
            data_dir="Z:/doom",
            family="ZDoom",
        ),
        iwad_directory="Z:/doom/iwads",
        default_iwad="Z:/doom/iwads/DOOM2.WAD",
        iwads=(DoomRunnerIWAD(name="Doom II: Hell on Earth", path="Z:/doom/iwads/DOOM2.WAD"),),
        maps_directory="Z:/doom/pwads",
        mods_last_used_dir="Z:/doom/mods",
        presets=(
            DoomRunnerPreset(
                name="Brutal Doom",
                selected_engine="doomdeck-uzdoom",
                selected_iwad="Z:/doom/iwads/DOOM2.WAD",
                mods=(DoomRunnerMod(path="Z:/doom/mods/brutal-doom/brutal-doom.pk3"),),
                alternative_paths=DoomRunnerPresetPaths(
                    config_dir="Z:/doom/configs/uzdoom/modern",
                    save_dir="Z:/doom/saves/brutal_doom",
                    screenshot_dir="Z:/doom/screenshots/brutal_doom",
                    demo_dir="Z:/doom/demos/brutal_doom",
                ),
                additional_args='-noautoload -config "Z:/doom/configs/uzdoom/modern/uzdoom.ini" +exec "Z:/doom/configs/uzdoom/modern/autoexec.cfg"',
                selected_config="Z:/doom/configs/uzdoom/modern/uzdoom.ini",
                selected_mappacks=("Z:/doom/pwads/sigil.wad",),
                load_maps_after_mods=True,
            ),
        ),
        selected_preset="Brutal Doom",
        content_groups={"mods": []},
        screen_width=1280,
        screen_height=800,
    )


def test_doomrunner_options_model_serializes_existing_contract() -> None:
    assert _doomrunner_options_model().as_json_object() == {
        "version": "1.9.2",
        "engines": {
            "default_engine": "doomdeck-uzdoom",
            "engine_list": [
                {
                    "id": "doomdeck-uzdoom",
                    "name": "UZDoom",
                    "path": "Z:/doom/source-ports/uzdoom/uzdoom.exe",
                    "config_dir": "Z:/doom/configs/uzdoom",
                    "data_dir": "Z:/doom",
                    "family": "ZDoom",
                },
            ],
        },
        "IWADs": {
            "auto_update": False,
            "directory": "Z:/doom/iwads",
            "search_subdirs": False,
            "default_iwad": "Z:/doom/iwads/DOOM2.WAD",
            "IWAD_list": [{"name": "Doom II: Hell on Earth", "path": "Z:/doom/iwads/DOOM2.WAD"}],
        },
        "maps": {
            "directory": "Z:/doom/pwads",
            "sort_column": 0,
            "sort_order": 0,
            "show_icons": False,
        },
        "mods": {
            "last_used_dir": "Z:/doom/mods",
            "show_icons": True,
        },
        "launch_options": {
            "launch_mode": 0,
            "map_name": "",
            "save_file": "",
            "map_name_demo": "",
            "demo_file_record": "",
            "demo_file_replay": "",
            "demo_file_resume_from": "",
            "demo_file_resume_to": "",
        },
        "multiplayer_options": {
            "is_multiplayer": False,
            "mult_role": 0,
            "host_name": "",
            "port": 5029,
            "net_mode": 0,
            "game_mode": 0,
            "player_count": 2,
            "team_damage": 0,
            "time_limit": 0,
            "frag_limit": 0,
            "player_name": "",
            "player_color": None,
        },
        "gameplay_options": {
            "skill_idx": 1,
            "skill_num": 1,
            "no_monsters": False,
            "fast_monsters": False,
            "monsters_respawn": False,
            "pistol_start": False,
            "allow_cheats": False,
            "dmflags1": 0,
            "dmflags2": 0,
            "dmflags3": 0,
        },
        "video_options": {
            "monitor_idx": 0,
            "resolution_x": 1280,
            "resolution_y": 800,
            "show_fps": False,
        },
        "audio_options": {
            "no_sound": False,
            "no_sfx": False,
            "no_music": False,
        },
        "global_options": {
            "use_preset_name_as_config_dir": False,
            "use_preset_name_as_save_dir": False,
            "use_preset_name_as_demo_dir": False,
            "use_preset_name_as_screenshot_dir": False,
            "additional_args": "",
            "cmd_prefix": "",
            "env_vars": {},
        },
        "presets": [
            {
                "name": "Brutal Doom",
                "selected_engine": "doomdeck-uzdoom",
                "selected_config": "Z:/doom/configs/uzdoom/modern/uzdoom.ini",
                "selected_IWAD": "Z:/doom/iwads/DOOM2.WAD",
                "selected_mappacks": ["Z:/doom/pwads/sigil.wad"],
                "mods": [{"path": "Z:/doom/mods/brutal-doom/brutal-doom.pk3", "checked": True}],
                "load_maps_after_mods": True,
                "alternative_paths": {
                    "config_dir": "Z:/doom/configs/uzdoom/modern",
                    "save_dir": "Z:/doom/saves/brutal_doom",
                    "demo_dir": "Z:/doom/demos/brutal_doom",
                    "screenshot_dir": "Z:/doom/screenshots/brutal_doom",
                },
                "additional_args": '-noautoload -config "Z:/doom/configs/uzdoom/modern/uzdoom.ini" +exec "Z:/doom/configs/uzdoom/modern/autoexec.cfg"',
                "env_vars": {},
                "compatibility_options": {
                    "compat_mode": -1,
                    "compatflags1": 0,
                    "compatflags2": 0,
                },
            },
        ],
        "selected_preset": "Brutal Doom",
        "content_groups": {"mods": []},
        "use_absolute_paths": True,
        "show_engine_output": True,
        "close_on_launch": False,
        "close_output_on_success": False,
        "check_for_updates": False,
        "ask_for_sandbox_permissions": False,
        "wrap_lines_in_txt_viewer": False,
        "options_storage": {
            "launch_opts": 1,
            "gameplay_opts": 1,
            "compat_opts": 2,
            "video_opts": 1,
            "audio_opts": 1,
        },
        "preset_search": {
            "panel_expanded": False,
            "case_sensitive": False,
            "use_regex": False,
        },
        "hide_map_label": False,
        "geometry": {
            "x": -2147483648,
            "y": -2147483648,
            "width": 0,
            "height": 0,
        },
        "app_style": None,
        "color_scheme": "system",
    }


def test_doomrunner_preset_defaults_to_no_config_mappacks_or_demo_dir() -> None:
    preset = DoomRunnerPreset(
        name="UZDoom",
        selected_engine="doomdeck-uzdoom",
        selected_iwad="Z:/doom/iwads/DOOM2.WAD",
        mods=(),
        alternative_paths=DoomRunnerPresetPaths(
            config_dir="Z:/doom/configs/uzdoom/modern",
            save_dir="Z:/doom/saves/uzdoom",
            screenshot_dir="Z:/doom/screenshots/uzdoom",
        ),
        additional_args="",
    ).as_json_object()

    assert preset["selected_config"] == ""
    assert preset["selected_mappacks"] == []
    assert preset["load_maps_after_mods"] is False
    assert preset["alternative_paths"] == {
        "config_dir": "Z:/doom/configs/uzdoom/modern",
        "save_dir": "Z:/doom/saves/uzdoom",
        "demo_dir": "",
        "screenshot_dir": "Z:/doom/screenshots/uzdoom",
    }


def _doomrunner_model(kind: str) -> Any:
    options = _doomrunner_options_model()
    preset = options.presets[0]
    return {
        "engine": options.engine,
        "iwad": options.iwads[0],
        "mod": preset.mods[0],
        "paths": preset.alternative_paths,
        "preset": preset,
        "options": options,
    }[kind]


DOOMRUNNER_REQUIRED_TEXT_FIELDS = [
    ("engine", "id", "Doom Runner engine id"),
    ("engine", "name", "Doom Runner engine name"),
    ("engine", "path", "Doom Runner engine path"),
    ("engine", "config_dir", "Doom Runner engine config directory"),
    ("engine", "data_dir", "Doom Runner engine data directory"),
    ("engine", "family", "Doom Runner engine family"),
    ("iwad", "name", "Doom Runner IWAD name"),
    ("iwad", "path", "Doom Runner IWAD path"),
    ("mod", "path", "Doom Runner mod path"),
    ("paths", "config_dir", "Doom Runner preset config directory"),
    ("paths", "save_dir", "Doom Runner preset save directory"),
    ("paths", "screenshot_dir", "Doom Runner preset screenshot directory"),
    ("preset", "name", "Doom Runner preset name"),
    ("preset", "selected_engine", "Doom Runner preset engine"),
    ("preset", "selected_iwad", "Doom Runner preset IWAD"),
    ("options", "version", "Doom Runner options version"),
    ("options", "iwad_directory", "Doom Runner IWAD directory"),
    ("options", "maps_directory", "Doom Runner maps directory"),
    ("options", "mods_last_used_dir", "Doom Runner mods directory"),
]


@pytest.mark.parametrize(("kind", "field", "label"), DOOMRUNNER_REQUIRED_TEXT_FIELDS)
def test_doomrunner_models_reject_blank_required_text(kind: str, field: str, label: str) -> None:
    with pytest.raises(DoomDeckError) as error:
        dataclasses.replace(_doomrunner_model(kind), **{field: "   "})

    assert str(error.value) == f"{label} must not be empty"


@pytest.mark.parametrize(("kind", "field", "label"), DOOMRUNNER_REQUIRED_TEXT_FIELDS)
def test_doomrunner_models_trim_required_text(kind: str, field: str, label: str) -> None:
    model = dataclasses.replace(_doomrunner_model(kind), **{field: "  Z:/doom/value  "})

    assert getattr(model, field) == "Z:/doom/value"


@pytest.mark.parametrize(
    ("kind", "field", "loose_value", "stored_value"),
    [
        ("paths", "demo_dir", Path("/doom/demos"), "/doom/demos"),
        ("preset", "selected_config", Path("/doom/configs/uzdoom.ini"), "/doom/configs/uzdoom.ini"),
        ("preset", "selected_mappacks", [Path("/doom/pwads/sigil.wad")], ("/doom/pwads/sigil.wad",)),
        ("options", "default_iwad", Path("/doom/iwads/DOOM2.WAD"), "/doom/iwads/DOOM2.WAD"),
    ],
)
def test_doomrunner_models_store_path_values_as_text(
    kind: str, field: str, loose_value: object, stored_value: object
) -> None:
    model = dataclasses.replace(_doomrunner_model(kind), **{field: loose_value})

    assert getattr(model, field) == stored_value


@pytest.mark.parametrize(("kind", "field"), [("preset", "mods"), ("options", "iwads"), ("options", "presets")])
def test_doomrunner_models_store_sequences_as_tuples(kind: str, field: str) -> None:
    original = _doomrunner_model(kind)
    items = list(getattr(original, field))

    model = dataclasses.replace(original, **{field: items})
    items.clear()

    assert getattr(model, field) == getattr(original, field)


def test_doomrunner_options_keep_their_own_copy_of_content_groups() -> None:
    content_groups: dict[str, object] = {"mods": []}
    options = dataclasses.replace(_doomrunner_options_model(), content_groups=content_groups)

    content_groups["wads"] = []

    assert options.as_json_object()["content_groups"] == {"mods": []}


def test_doomrunner_options_model_rejects_unknown_selected_preset() -> None:
    with pytest.raises(DoomDeckError, match="Selected Doom Runner preset"):
        DoomRunnerOptions(
            version="1.9.2",
            engine=DoomRunnerEngine(
                id="doomdeck-uzdoom",
                name="UZDoom",
                path="Z:/doom/source-ports/uzdoom/uzdoom.exe",
                config_dir="Z:/doom/configs/uzdoom",
                data_dir="Z:/doom",
                family="ZDoom",
            ),
            iwad_directory="Z:/doom/iwads",
            default_iwad="Z:/doom/iwads/DOOM2.WAD",
            iwads=(DoomRunnerIWAD(name="Doom II: Hell on Earth", path="Z:/doom/iwads/DOOM2.WAD"),),
            maps_directory="Z:/doom/pwads",
            mods_last_used_dir="Z:/doom/mods",
            presets=(),
            selected_preset="Missing",
            screen_width=1280,
            screen_height=800,
        )


def test_doomrunner_options_model_matches_existing_dict_builder(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    dirs.brutal.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_text("", encoding="utf-8")
    (dirs.brutal / "brutal-doom.pk3").write_text("", encoding="utf-8")
    manifest = {
        "presets": [
            {
                "name": "Brutal Doom",
                "iwad": str(dirs.iwads / "DOOM2.WAD"),
                "files": [str(dirs.brutal / "brutal-doom.pk3")],
                "config": str(dirs.uzdoom_config / "modern" / "uzdoom.ini"),
                "autoexec": str(dirs.uzdoom_config / "modern" / "autoexec.cfg"),
            },
        ],
        "content_groups": {"mods": []},
    }

    model = build_doomrunner_options_model(dirs, manifest)

    assert model.selected_preset == "Brutal Doom"
    assert model.as_json_object() == build_doomrunner_options(dirs, manifest)


def test_doomrunner_options_omit_modded_presets_without_installed_mod_files(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_text("", encoding="utf-8")
    manifest = {
        "presets": [
            {
                "name": "Vanilla Doom",
                "iwad": str(dirs.iwads / "DOOM2.WAD"),
                "files": [],
                "config": str(dirs.uzdoom_config / "classic" / "uzdoom.ini"),
                "autoexec": str(dirs.uzdoom_config / "classic" / "autoexec.cfg"),
            },
            {
                "name": "Brutal Doom",
                "iwad": str(dirs.iwads / "DOOM2.WAD"),
                "files": [str(dirs.brutal / "brutal-doom.pk3")],
                "config": str(dirs.uzdoom_config / "modern" / "uzdoom.ini"),
                "autoexec": str(dirs.uzdoom_config / "modern" / "autoexec.cfg"),
            },
        ]
    }

    options = build_doomrunner_options(dirs, manifest)

    preset_names = [preset["name"] for preset in options["presets"]]
    assert preset_names == ["Vanilla Doom"]
    assert options["selected_preset"] == "Vanilla Doom"


def test_doomrunner_options_accept_typed_manifest(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    dirs.brutal.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_text("", encoding="utf-8")
    (dirs.brutal / "brutal-doom.pk3").write_text("", encoding="utf-8")
    manifest = PresetManifest(
        generated_at="2026-06-12T12:00:00",
        root=dirs.root,
        engine=EngineSpec(
            name="UZDoom",
            executable=dirs.uzdoom / "uzdoom.exe",
            family="UZDoom/ZDoom",
            config_directory=dirs.uzdoom_config,
            data_directory=dirs.root,
        ),
        iwad_directory=dirs.iwads,
        pwad_directory=dirs.pwads,
        mod_directories={"brutal_doom": dirs.brutal},
        presets=(
            Preset(
                name="Brutal Doom",
                category="Brutal Doom",
                engine="UZDoom",
                iwad=dirs.iwads / "DOOM2.WAD",
                files=(dirs.brutal / "brutal-doom.pk3",),
                config=dirs.uzdoom_config / "modern" / "uzdoom.ini",
                autoexec=dirs.uzdoom_config / "modern" / "autoexec.cfg",
                launcher=dirs.launchers / "Brutal_Doom.sh",
            ),
        ),
        content_groups={"mods": []},
    )

    options = build_doomrunner_options(dirs, manifest)

    assert options["selected_preset"] == "Brutal Doom"
    assert options["presets"][0]["mods"] == [{"path": proton_windows_path(dirs.brutal / "brutal-doom.pk3"), "checked": True}]
    assert options["content_groups"] == {"mods": []}


def test_doomrunner_live_config_refuses_to_write_while_doomrunner_is_running(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")

    with pytest.raises(DoomDeckError, match="Doom Runner appears to be running"):
        write_doomrunner_live_config(
            dirs,
            {"presets": []},
            DoomRunnerLiveConfigSettings(dry_run=False),
            logger,
            process_detector=lambda _patterns: True,
        )


def test_doomrunner_live_config_writes_options_and_preset_directories(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_text("", encoding="utf-8")
    extra_options_path = tmp_path / "compatdata" / "DoomRunner" / "options.json"
    logger = logging.getLogger("test")
    manifest = {
        "presets": [
            {
                "name": "Brutal Doom",
                "iwad": str(dirs.iwads / "DOOM2.WAD"),
                "files": [str(dirs.brutal / "brutal-doom.pk3")],
                "config": str(dirs.uzdoom_config / "modern" / "uzdoom.ini"),
                "autoexec": str(dirs.uzdoom_config / "modern" / "autoexec.cfg"),
            },
        ]
    }

    write_doomrunner_live_config(
        dirs,
        manifest,
        DoomRunnerLiveConfigSettings(dry_run=False, extra_options_paths=(extra_options_path,)),
        logger,
        process_detector=lambda _patterns: False,
    )

    assert doomrunner_options_paths(dirs)[0].exists()
    assert doomrunner_options_paths(dirs)[1].exists()
    assert doomrunner_options_paths(dirs)[2].exists()
    assert extra_options_path.exists()
    assert (dirs.saves / "brutal_doom").is_dir()
    assert (dirs.screenshots / "brutal_doom").is_dir()
