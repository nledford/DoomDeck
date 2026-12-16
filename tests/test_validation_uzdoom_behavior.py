from __future__ import annotations

from pathlib import Path

import pytest

from doomdeck.application.validation_uzdoom import validate_uzdoom_configs
from doomdeck.domain.models import Dirs, ValidationItem, ValidationLevel
from doomdeck.domain.paths import build_dirs

PROFILES = ("classic", "modern", "brutal", "project-brutality")
COMMON_BINDINGS = [
    "use_joystick true",
    "bind e +deck_use_select",
    'bind capslock "toggle cl_run"',
    "bind f6 quicksave",
    "bind f9 quickload",
    "bind mouse1 +attack",
    "bind mouse2 +altattack",
    "bind mwheelup weapnext",
    "bind mwheeldown weapprev",
]
PROFILE_BINDINGS = {
    "classic": ["bind leftctrl +deck_menu_back", "bind space +deck_use_select"],
    "modern": ["bind leftctrl +deck_crouch_back", "bind space +jump"],
    "brutal": ["bind leftctrl +deck_crouch_back", "bind space +jump"],
    "project-brutality": ["bind leftctrl +deck_crouch_back", "bind space +jump"],
}


def bindings_for(profile: str) -> list[str]:
    return [*COMMON_BINDINGS, *PROFILE_BINDINGS[profile]]


def write_profile(dirs: Dirs, profile: str, lines: list[str]) -> Path:
    folder = dirs.uzdoom_config / profile
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "uzdoom.ini").write_text("", encoding="utf-8")
    autoexec = folder / "autoexec.cfg"
    autoexec.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return autoexec


def binding_items(items: list[ValidationItem], profile: str, autoexec: Path) -> tuple[ValidationLevel, ValidationLevel]:
    levels = {item.message: item.level for item in items}
    return (
        levels[f"{profile} UZDoom Steam Deck keyboard/mouse bindings: {autoexec}"],
        levels[f"{profile} UZDoom avoids unsafe direct stick-click quick load: {autoexec}"],
    )


def test_missing_profile_files_fail_for_every_profile(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    items: list[ValidationItem] = []

    validate_uzdoom_configs(items, dirs, deck=True)

    expected = []
    for profile in PROFILES:
        expected.append(ValidationItem(ValidationLevel.FAIL, f"{profile} UZDoom autoexec missing: {dirs.uzdoom_config / profile / 'autoexec.cfg'}"))
        expected.append(ValidationItem(ValidationLevel.FAIL, f"{profile} UZDoom ini missing: {dirs.uzdoom_config / profile / 'uzdoom.ini'}"))
    assert items == expected


@pytest.mark.parametrize("profile", PROFILES)
def test_deck_profile_with_every_binding_passes(tmp_path: Path, profile: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    autoexec = write_profile(dirs, profile, [line.upper() for line in bindings_for(profile)])
    items: list[ValidationItem] = []

    validate_uzdoom_configs(items, dirs, deck=True)

    assert binding_items(items, profile, autoexec) == (ValidationLevel.PASS, ValidationLevel.PASS)
    assert f"{profile} UZDoom ini missing: {autoexec.parent / 'uzdoom.ini'}" not in {item.message for item in items}


@pytest.mark.parametrize(("profile", "missing"), [(profile, line) for profile in PROFILES for line in bindings_for(profile)])
def test_deck_profile_missing_a_binding_fails(tmp_path: Path, profile: str, missing: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    autoexec = write_profile(dirs, profile, [line for line in bindings_for(profile) if line != missing])
    items: list[ValidationItem] = []

    validate_uzdoom_configs(items, dirs, deck=True)

    assert binding_items(items, profile, autoexec) == (ValidationLevel.FAIL, ValidationLevel.PASS)


def test_classic_profile_with_modern_bindings_fails(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    autoexec = write_profile(dirs, "classic", bindings_for("modern"))
    items: list[ValidationItem] = []

    validate_uzdoom_configs(items, dirs, deck=True)

    assert binding_items(items, "classic", autoexec)[0] == ValidationLevel.FAIL


@pytest.mark.parametrize("unsafe", ["bind pad_rthumb quickload", "bind pad_lthumb quicksave"])
def test_deck_profile_with_a_stick_click_quick_load_fails(tmp_path: Path, unsafe: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    autoexec = write_profile(dirs, "modern", [*bindings_for("modern"), unsafe.upper()])
    items: list[ValidationItem] = []

    validate_uzdoom_configs(items, dirs, deck=True)

    assert binding_items(items, "modern", autoexec) == (ValidationLevel.PASS, ValidationLevel.FAIL)


@pytest.mark.usefixtures("gbk_default_encoding")
def test_autoexec_is_read_as_utf8_under_a_multibyte_locale(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    lines = bindings_for("modern")
    autoexec = write_profile(dirs, "modern", ["// Doom —" + lines[0], *lines[1:]])
    items: list[ValidationItem] = []

    validate_uzdoom_configs(items, dirs, deck=True)

    assert binding_items(items, "modern", autoexec) == (ValidationLevel.PASS, ValidationLevel.PASS)


def test_desktop_profiles_skip_the_deck_binding_checks(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    for profile in PROFILES:
        write_profile(dirs, profile, [])
    items: list[ValidationItem] = []

    validate_uzdoom_configs(items, dirs, deck=False)

    assert items == []
