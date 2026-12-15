from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from doomdeck.domain.doomrunner import (
    DoomRunnerEngine,
    DoomRunnerIWAD,
    DoomRunnerMod,
    DoomRunnerOptions,
    DoomRunnerPreset,
    DoomRunnerPresetPaths,
)
from doomdeck.domain.models import DoomDeckError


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
