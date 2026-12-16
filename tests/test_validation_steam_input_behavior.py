from __future__ import annotations

from pathlib import Path

import pytest
from fakes import file_workspace

from doomdeck.application.steam_input import (
    managed_steam_input_profile_path,
    write_managed_steam_input_profile,
)
from doomdeck.application.validation_steam import validate_steam_input_profile
from doomdeck.domain.models import Dirs, ValidationItem, ValidationLevel
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.steam_library import VdfSteamLibrary

PASS, FAIL = ValidationLevel.PASS, ValidationLevel.FAIL
SWITCHES_GROUP_ID = '"id"\t\t"6"'


def write_profile(tmp_path: Path) -> tuple[Dirs, Path]:
    dirs = build_dirs(tmp_path / "Doom")
    return dirs, write_managed_steam_input_profile(dirs, file_workspace(dirs.backups), VdfSteamLibrary())


def levels(dirs: Dirs) -> tuple[ValidationLevel, ...]:
    items: list[ValidationItem] = []
    validate_steam_input_profile(items, dirs, VdfSteamLibrary())
    return tuple(item.level for item in items)


def test_a_missing_profile_fails(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    items: list[ValidationItem] = []

    validate_steam_input_profile(items, dirs, VdfSteamLibrary())

    assert items == [ValidationItem(FAIL, f"DoomDeck Steam Input profile missing: {managed_steam_input_profile_path(dirs)}")]


def test_the_generated_profile_passes(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    items: list[ValidationItem] = []

    validate_steam_input_profile(items, dirs, VdfSteamLibrary())

    assert items == [
        ValidationItem(PASS, f"DoomDeck Steam Input keyboard/mouse bindings: {path}"),
        ValidationItem(PASS, f"DoomDeck Steam Input gyro is disabled: {path}"),
        ValidationItem(PASS, f"DoomDeck Steam Input quick load requires long press: {path}"),
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"controller_type"\t\t"controller_neptune"', '"controller_type"\t\t"controller_xbox"'),
        ("DoomDeck Hybrid KB/M", "Some Other Layout"),
        ("key_press F, Flashlight / zoom / mod utility, , ", "key_press H, Flashlight / zoom / mod utility, , "),
        ('"touch_menu_button_16"', '"touch_menu_button_99"'),
    ],
)
def test_a_profile_missing_a_binding_fails_the_binding_check(tmp_path: Path, old: str, new: str) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    assert levels(dirs) == (FAIL, PASS, PASS)


@pytest.mark.parametrize("gyro", ['"Gyro"\t\t"1"', "// GYRO ACTIVE"])
def test_a_profile_using_the_gyro_fails_the_gyro_check(tmp_path: Path, gyro: str) -> None:
    dirs, path = write_profile(tmp_path)
    path.write_text(path.read_text(encoding="utf-8") + gyro + "\n", encoding="utf-8")

    assert levels(dirs) == (PASS, FAIL, PASS)


def test_a_second_switches_group_fails_the_quick_load_check(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    path.write_text(text + f'"group"\n{{\n\t{SWITCHES_GROUP_ID}\n}}\n', encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, FAIL)


def test_a_changed_switches_group_fails_the_quick_load_check(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    group_start = text.index(SWITCHES_GROUP_ID)
    path.write_text(text[:group_start] + SWITCHES_GROUP_ID + '\n\t\t"note"\t\t"edited"' + text[group_start + len(SWITCHES_GROUP_ID) :], encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, FAIL)


def test_a_profile_without_a_switches_group_fails_the_quick_load_check(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace(SWITCHES_GROUP_ID, '"id"\t\t"60"'), encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, FAIL)


@pytest.mark.parametrize("tail", ['"group"\n', '"group"\n{\n\t"id"\t\t"7"\n', '"group"\n{\n\t"id"\t\t"7"\n}\n"group"'])
def test_trailing_incomplete_groups_do_not_hide_the_switches_group(tmp_path: Path, tail: str) -> None:
    dirs, path = write_profile(tmp_path)
    path.write_text(path.read_text(encoding="utf-8") + tail, encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, PASS)


def switches_group_span(text: str) -> tuple[int, int]:
    """Return where the switches group's `"group"` marker starts and where its block ends."""
    start = text.rindex('"group"', 0, text.index(SWITCHES_GROUP_ID))
    depth = 0
    for index in range(text.index("{", start), len(text)):
        depth += (text[index] == "{") - (text[index] == "}")
        if depth == 0:
            return start, index + 1
    raise AssertionError("unclosed switches group")


def test_a_switches_group_at_the_start_of_the_profile_is_found(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    start, end = switches_group_span(text)
    path.write_text(text[start:end] + "\n" + text[:start] + text[end:], encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, PASS)


def test_a_brace_just_before_the_switches_group_is_not_part_of_it(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    start, _end = switches_group_span(text)
    path.write_text(text[:start] + "{" + text[start:], encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, PASS)


def test_a_switches_group_right_after_the_previous_group_is_found(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    start, _end = switches_group_span(text)
    assert text[start - 3 : start] == "}\n\t"
    path.write_text(text[: start - 2] + text[start:], encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, PASS)


def test_text_after_the_switches_group_is_not_part_of_it(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    _start, end = switches_group_span(text)
    path.write_text(text[:end] + " " + text[end + 1 :], encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, PASS)


def test_a_change_just_before_the_switches_group_closes_fails_the_quick_load_check(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    _start, end = switches_group_span(text)
    path.write_text(text[: end - 2] + " " + text[end - 1 :], encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, FAIL)


def test_undecodable_bytes_in_the_profile_are_ignored(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    path.write_bytes(b"\xff// \xfe\n" + path.read_bytes())

    assert levels(dirs) == (PASS, PASS, PASS)


@pytest.mark.usefixtures("gbk_default_encoding")
def test_the_profile_is_read_as_utf8_under_a_multibyte_locale(tmp_path: Path) -> None:
    dirs, path = write_profile(tmp_path)
    text = path.read_text(encoding="utf-8")
    needle = "key_press SPACE, Jump / use, , "
    assert needle in text
    path.write_text(text.replace(needle, "—" + needle), encoding="utf-8")

    assert levels(dirs) == (PASS, PASS, PASS)
