"""Applying graphics settings to an existing uzdoom.ini without disturbing the rest of the file."""
from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fakes import file_workspace

from doomdeck.application.control_mapping import build_uzdoom_control_profiles
from doomdeck.application.uzdoom import build_uzdoom_ini, write_uzdoom_configs
from doomdeck.domain.graphics import GraphicsSettings
from doomdeck.domain.paths import build_dirs

LOGGER = logging.getLogger("doomdeck.test.uzdoom_graphics")
CUSTOM = GraphicsSettings("custom", 1600, 900)
CUSTOM_VALUES = "vid_defwidth=1600\nvid_defheight=900\n"
HIGH_VALUES = (
    "vid_fullscreen=true\nvid_vsync=true\ngl_fxaa=1\ngl_multisample=1\ngl_ssao=1\n"
    "gl_light_shadowmap=true\ngl_texture_filter=1\ngl_texture_filter_anisotropic=16\n"
)


def apply(tmp_path: Path, ini: str, graphics: GraphicsSettings = CUSTOM, fields: set[str] | None = None) -> str:
    dirs = build_dirs(tmp_path / "Doom")
    path = dirs.uzdoom_config / build_uzdoom_control_profiles()[0].directory_name / "uzdoom.ini"
    path.parent.mkdir(parents=True)
    path.write_bytes(ini.encode("utf-8"))
    write_uzdoom_configs(
        dirs,
        file_workspace(dirs.backups, LOGGER),
        LOGGER,
        graphics=graphics,
        apply_graphics=True,
        graphics_fields=fields,
    )
    return path.read_bytes().decode("utf-8")


@pytest.mark.parametrize(
    ("ini", "expected"),
    [
        ("[GlobalSettings]\nfov=90\nfps=1", f"[GlobalSettings]\nfov=90\nfps=1\n{CUSTOM_VALUES}"),
        ("[GlobalSettings]\nfov=90\n", f"[GlobalSettings]\nfov=90\n{CUSTOM_VALUES}"),
        ("[GlobalSettings]\n; see [docs]\nfov=90\n", f"[GlobalSettings]\n; see [docs]\nfov=90\n{CUSTOM_VALUES}"),
        (
            "[GlobalSettings]\nfov=90\n[Other]\nvid_defwidth=640\n",
            f"[GlobalSettings]\nfov=90\n{CUSTOM_VALUES}[Other]\nvid_defwidth=640\n",
        ),
        (
            "[GlobalSettings]\na=1\n[GlobalSettings]\nb=2\n",
            f"[GlobalSettings]\na=1\n{CUSTOM_VALUES}[GlobalSettings]\nb=2\n",
        ),
        (
            "[GlobalSettings]\ngl_ssao=1\nvid_defwidth=640=old\nvid_defheight=480\n",
            f"[GlobalSettings]\ngl_ssao=1\n{CUSTOM_VALUES}",
        ),
    ],
)
def test_values_go_at_the_end_of_the_global_settings_section(tmp_path: Path, ini: str, expected: str) -> None:
    assert apply(tmp_path, ini) == expected


@pytest.mark.parametrize(
    ("ini", "expected"),
    [
        ("[Other]\nx=1\ny=2", f"[Other]\nx=1\ny=2\n\n[GlobalSettings]\n{CUSTOM_VALUES}"),
        ("[Other]\nx=1\ny=2\n", f"[Other]\nx=1\ny=2\n\n[GlobalSettings]\n{CUSTOM_VALUES}"),
    ],
)
def test_missing_global_settings_section_is_appended(tmp_path: Path, ini: str, expected: str) -> None:
    assert apply(tmp_path, ini) == expected


def test_preset_change_replaces_every_preset_setting(tmp_path: Path) -> None:
    ini = "[GlobalSettings]\ngl_ssao=0\nvid_defwidth=640\nfov=90\n"

    assert apply(tmp_path, ini, GraphicsSettings("high")) == f"[GlobalSettings]\nfov=90\n{HIGH_VALUES}"


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"preset"}, f"[GlobalSettings]\nvid_defwidth=640\n{HIGH_VALUES}"),
        ({"width"}, "[GlobalSettings]\ngl_ssao=0\nvid_defwidth=1600\nvid_defheight=900\n"),
        ({"height"}, "[GlobalSettings]\ngl_ssao=0\nvid_defwidth=1600\nvid_defheight=900\n"),
    ],
)
def test_only_the_chosen_graphics_fields_change(tmp_path: Path, fields: set[str], expected: str) -> None:
    ini = "[GlobalSettings]\ngl_ssao=0\nvid_defwidth=640\n"

    assert apply(tmp_path, ini, GraphicsSettings("high", 1600, 900), fields) == expected


def test_choosing_a_field_without_a_value_leaves_the_file_alone(tmp_path: Path) -> None:
    assert apply(tmp_path, "[Other]\nx=1\n", CUSTOM, {"fps"}) == "[Other]\nx=1\n"


@pytest.mark.usefixtures("ascii_locale")
def test_existing_ini_is_read_as_utf8_under_any_locale(tmp_path: Path) -> None:
    assert apply(tmp_path, "; café\n[GlobalSettings]\n") == f"; café\n[GlobalSettings]\n{CUSTOM_VALUES}"


def test_new_ini_uses_the_device_preset_without_explicit_graphics(tmp_path: Path) -> None:
    deck = build_uzdoom_ini(iwads=tmp_path)
    desktop = build_uzdoom_ini(False, iwads=tmp_path)

    assert "vid_rendermode=4\n" in deck
    assert "vid_maxfps=60\n" in deck
    assert "vid_rendermode" not in desktop
    assert "gl_texture_filter=1\n" in desktop


def test_new_ini_sets_a_resolution_only_with_both_width_and_height(tmp_path: Path) -> None:
    ini = build_uzdoom_ini(iwads=tmp_path, graphics=GraphicsSettings("custom", 1600))

    assert "vid_def" not in ini
