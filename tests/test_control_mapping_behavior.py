from __future__ import annotations

import logging

import pytest
from fakes import file_workspace

from doomdeck.application.control_mapping import (
    build_default_control_scheme,
    build_uzdoom_control_profile,
    build_uzdoom_control_profiles,
)
from doomdeck.application.uzdoom import write_uzdoom_configs
from doomdeck.domain.control_mapping import (
    ControlAction,
    ControlProfile,
    KeyboardMouseOutput,
    OutputKind,
    PhysicalInput,
)
from doomdeck.domain.games import GAMES
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.steam_input_vdf import render_steam_input_layout


def test_default_control_scheme_uses_keyboard_mouse_layout_without_gyro() -> None:
    scheme = build_default_control_scheme()
    outputs = [binding.output.steam_input_binding() for binding in scheme.bindings]

    assert not scheme.gyro_enabled
    assert {"W", "A", "S", "D"} <= {
        binding.output.value
        for binding in scheme.bindings
        if binding.physical_input == PhysicalInput.LEFT_STICK and binding.action == ControlAction.MOVE
    }
    assert any("mouse_button LEFT" in output for output in outputs)
    assert any("mouse_button RIGHT" in output for output in outputs)
    assert any("mouse_wheel SCROLL_UP" in output for output in outputs)
    assert any("mouse_wheel SCROLL_DOWN" in output for output in outputs)
    assert scheme.sensitivity.right_trackpad == 50
    assert scheme.sensitivity.right_stick == 35


def test_back_grips_are_mapped_with_safe_quickload_long_press() -> None:
    scheme = build_default_control_scheme()

    grip_actions = {binding.physical_input: binding for binding in scheme.bindings if binding.physical_input in {PhysicalInput.L4, PhysicalInput.R4, PhysicalInput.L5, PhysicalInput.R5}}

    assert grip_actions[PhysicalInput.L4].action == ControlAction.JUMP
    assert grip_actions[PhysicalInput.R4].action == ControlAction.CROUCH
    assert grip_actions[PhysicalInput.L5].action == ControlAction.QUICK_SAVE
    assert grip_actions[PhysicalInput.R5].action == ControlAction.QUICK_LOAD
    assert grip_actions[PhysicalInput.R5].activation == "Long_Press"
    assert grip_actions[PhysicalInput.R5].long_press_ms == 1500


def test_left_trackpad_radial_maps_weapon_slots_and_mod_utilities() -> None:
    scheme = build_default_control_scheme()
    radial_bindings = scheme.bindings_for(PhysicalInput.LEFT_TRACKPAD)

    assert any(binding.action == ControlAction.DIRECT_WEAPON and binding.output.value == "1-9,0" for binding in radial_bindings)
    assert {binding.output.value for binding in radial_bindings if binding.layer == "radial"} >= {"Q", "F", "G", "U", "LEFT_ALT", "L"}


def test_profile_variants_preserve_mod_specific_keys() -> None:
    modern = build_uzdoom_control_profile(ControlProfile.MODERN)
    brutal = build_uzdoom_control_profile(ControlProfile.BRUTAL_DOOM)
    project_brutality = build_uzdoom_control_profile(ControlProfile.PROJECT_BRUTALITY)

    modern_bindings = {(binding.input_name, binding.command) for binding in modern.bindings}
    brutal_keys = {binding.input_name for binding in brutal.bindings}
    project_brutality_keys = {binding.input_name for binding in project_brutality.bindings}

    assert ("q", "weapprev") in modern_bindings
    assert ("capslock", '"toggle cl_run"') in modern_bindings
    assert ("tab", "togglemap") in modern_bindings
    assert ("0", "slot 0") in modern_bindings
    assert "q" not in brutal_keys
    assert not {"q", "f", "g", "u", "leftalt", "l"} & project_brutality_keys


@pytest.mark.parametrize(
    ("game", "commands"),
    [
        ("heretic", ("+moveup", "+movedown", "land")),
        ("hexen", ("+moveup", "+movedown", "land")),
        ("strife", ('"showpop 1"', '"showpop 2"', '"showpop 3"')),
    ],
)
def test_game_radial_keys_emit_inventory_and_utility_commands(tmp_path, game, commands) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups), logging.getLogger("test"))

    radial = {
        binding.output.value: binding.output.steam_input_binding()
        for binding in build_default_control_scheme().bindings_for(PhysicalInput.LEFT_TRACKPAD)
        if binding.layer == "radial"
    }
    layout = render_steam_input_layout(build_default_control_scheme())
    autoexec = (dirs.uzdoom_config / game / "autoexec.cfg").read_text()
    for steam_key, port_key, command in zip(
        ("Q", "F", "G", "U", "LEFT_ALT", "L"),
        ("q", "f", "g", "u", "leftalt", "l"),
        ("invprev", "invuse", "invnext", *commands),
    ):
        assert radial[steam_key].startswith(f"key_press {steam_key},")
        assert radial[steam_key] in layout
        assert f"bind {port_key} {command}\n" in autoexec
    assert "sv_allowjump true\n" in autoexec
    assert "bind space +jump\n" in autoexec
    assert "bind F9 quickload\n" in autoexec
    assert "bind e +deck_use_select\n" in autoexec
    assert (dirs.uzdoom_config / game / "uzdoom.ini").is_file()


def test_chex_profiles_use_classic_doom_controls_and_all_games_have_profiles(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups), logging.getLogger("test"))
    classic = (dirs.uzdoom_config / "classic" / "autoexec.cfg").read_text()
    profiles = build_uzdoom_control_profiles()
    names = [profile.directory_name for profile in profiles]
    assert len(names) == len(set(names))
    for game in GAMES:
        profile = game.profile or game.id
        assert (dirs.uzdoom_config / profile / "uzdoom.ini").is_file()
        assert (dirs.uzdoom_config / profile / "autoexec.cfg").is_file()
    for game in ("chex", "chex3"):
        autoexec = (dirs.uzdoom_config / game / "autoexec.cfg").read_text()
        assert autoexec.splitlines()[4:] == classic.splitlines()[4:]


def test_scheme_documents_three_alternatives_and_evidence() -> None:
    scheme = build_default_control_scheme()

    assert len(scheme.alternatives) == 3
    assert any("GZDoom" in source for source in scheme.evidence)
    assert any("Brutal Doom" in source for source in scheme.evidence)
    assert "no gyro" in scheme.description.lower()


@pytest.mark.parametrize(
    ("kind", "value", "label", "binding"),
    [
        ("key", "SPACE", "Jump", "key_press SPACE, Jump, , "),
        ("mouse_button", "LEFT", "Fire", "mouse_button LEFT, Fire, , "),
        ("mouse_wheel", "SCROLL_UP", "Next weapon", "mouse_wheel SCROLL_UP, Next weapon, , "),
        ("disabled", "", "Unused", "controller_action empty_binding, , "),
        ("mouse", "mouse_joystick", "Aim", "mouse_joystick"),
        ("radial_menu", "weapon_radial", "Weapons", "weapon_radial"),
    ],
)
def test_keyboard_mouse_outputs_render_steam_input_bindings(kind: OutputKind, value: str, label: str, binding: str) -> None:
    assert KeyboardMouseOutput(kind=kind, value=value, label=label).steam_input_binding() == binding
