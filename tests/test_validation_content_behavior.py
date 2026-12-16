from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from fakes import make_doomrunner_manifest, make_doomrunner_preset

from doomdeck.application.validation_content import (
    validate_managed_mods,
    validate_preset_manifest,
    validate_preset_references,
    validate_wads,
)
from doomdeck.domain.models import Dirs, ValidationItem, ValidationLevel
from doomdeck.domain.paths import build_dirs

PASS, WARN, FAIL = ValidationLevel.PASS, ValidationLevel.WARN, ValidationLevel.FAIL


def make_dirs(tmp_path: Path) -> Dirs:
    dirs = build_dirs(tmp_path / "Doom")
    for folder in (dirs.iwads, dirs.pwads, dirs.brutal, dirs.project_brutality, dirs.doomrunner_config):
        folder.mkdir(parents=True, exist_ok=True)
    return dirs


def messages(items: list[ValidationItem]) -> dict[str, ValidationLevel]:
    return {item.message: item.level for item in items}


def test_wads_fail_without_an_iwad_and_warn_without_add_ons(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    (dirs.iwads / "notes.txt").write_text("", encoding="utf-8")
    (dirs.iwads / "doom2.wad").mkdir()
    items: list[ValidationItem] = []

    validate_wads(items, dirs)

    assert items == [
        ValidationItem(FAIL, f"No IWADs found in {dirs.iwads}"),
        ValidationItem(WARN, f"No add-on WADs found in {dirs.pwads}"),
    ]


def test_wads_list_the_present_iwads_in_name_order(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    for name in ("heretic.wad", "DOOM2.WAD", "Plutonia.Wad", "other.wad"):
        (dirs.iwads / name).write_bytes(b"iwad")
    items: list[ValidationItem] = []

    validate_wads(items, dirs)

    assert items[0] == ValidationItem(PASS, "IWADs present: DOOM2.WAD, Plutonia.Wad, heretic.wad")


@pytest.mark.parametrize(("expansion", "base"), [("HEXDD.WAD", "HEXEN.WAD"), ("sve.wad", "Strife1.wad")])
def test_an_expansion_with_its_base_game_has_no_warning(tmp_path: Path, expansion: str, base: str) -> None:
    dirs = make_dirs(tmp_path)
    (dirs.iwads / expansion).write_bytes(b"iwad")
    (dirs.iwads / base).write_bytes(b"iwad")
    items: list[ValidationItem] = []

    validate_wads(items, dirs)

    assert [item for item in items if "requires base game files" in item.message] == []


def test_an_expansion_without_its_base_game_warns_by_name(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    (dirs.iwads / "HEXDD.WAD").write_bytes(b"iwad")
    items: list[ValidationItem] = []

    validate_wads(items, dirs)

    assert items[1] == ValidationItem(WARN, "Hexen: Deathkings of the Dark Citadel requires base game files: hexen.wad")


def test_add_on_wads_are_listed_in_name_order(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    for name in ("b.wad", "A.WAD", "c.Wad", "readme.txt"):
        (dirs.pwads / name).write_bytes(b"pwad")
    items: list[ValidationItem] = []

    validate_wads(items, dirs)

    assert items[-1] == ValidationItem(PASS, f"Add-on WADs present in {dirs.pwads}: A.WAD, b.wad")


def test_eight_add_on_wads_are_all_listed(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    names = [f"map{index}.wad" for index in range(1, 9)]
    for name in names:
        (dirs.pwads / name).write_bytes(b"pwad")
    items: list[ValidationItem] = []

    validate_wads(items, dirs)

    assert items[-1] == ValidationItem(PASS, f"Add-on WADs present in {dirs.pwads}: {', '.join(names)}")


def test_more_than_eight_add_on_wads_are_sampled_with_a_total(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    names = [f"map{index}.wad" for index in range(1, 10)]
    for name in names:
        (dirs.pwads / name).write_bytes(b"pwad")
    items: list[ValidationItem] = []

    validate_wads(items, dirs)

    assert items[-1] == ValidationItem(PASS, f"Add-on WADs present in {dirs.pwads}: {', '.join(names[:8])}, ... (9 total)")


def write_project_brutality(dirs: Dirs, members: list[str]) -> Path:
    alias = dirs.project_brutality / "project-brutality.pk3"
    with zipfile.ZipFile(alias, "w") as archive:
        for member in members:
            archive.writestr(member, "")
    return alias


def test_missing_mods_are_warnings(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    items: list[ValidationItem] = []

    validate_managed_mods(items, dirs)

    assert items == [
        ValidationItem(WARN, f"Brutal Doom alias exists for Brutal presets: {dirs.brutal / 'brutal-doom.pk3'}"),
        ValidationItem(WARN, f"Project Brutality alias exists for Project Brutality preset: {dirs.project_brutality / 'project-brutality.pk3'}"),
    ]


def test_installed_mods_without_metadata_warn_about_the_metadata(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    (dirs.brutal / "brutal-doom.pk3").write_bytes(b"pk3")
    alias = write_project_brutality(dirs, ["readme.txt"])
    items: list[ValidationItem] = []

    validate_managed_mods(items, dirs)

    assert items == [
        ValidationItem(PASS, f"Brutal Doom alias exists for Brutal presets: {dirs.brutal / 'brutal-doom.pk3'}"),
        ValidationItem(WARN, f"Brutal Doom managed update metadata exists: {dirs.brutal / 'brutal-doom.json'}"),
        ValidationItem(PASS, f"Project Brutality alias exists for Project Brutality preset: {alias}"),
        ValidationItem(WARN, f"Project Brutality managed update metadata exists: {dirs.project_brutality / 'project-brutality.json'}"),
        ValidationItem(WARN, f"Project Brutality archive has expected UZDoom root files: {alias}"),
    ]


def test_installed_mods_with_metadata_and_root_files_pass(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    (dirs.brutal / "brutal-doom.pk3").write_bytes(b"pk3")
    (dirs.brutal / "brutal-doom.json").write_text("{}", encoding="utf-8")
    alias = write_project_brutality(dirs, ["PB/ZScript.zc", "PB/GAMEINFO.txt"])
    (dirs.project_brutality / "project-brutality.json").write_text("{}", encoding="utf-8")
    items: list[ValidationItem] = []

    validate_managed_mods(items, dirs)

    assert [item.level for item in items] == [PASS] * 5
    assert items[-1] == ValidationItem(PASS, f"Project Brutality archive has expected UZDoom root files: {alias}")


@pytest.mark.parametrize("members", [["zscript.zc"], ["gameinfo.txt"]])
def test_project_brutality_missing_a_root_file_warns(tmp_path: Path, members: list[str]) -> None:
    dirs = make_dirs(tmp_path)
    alias = write_project_brutality(dirs, members)
    items: list[ValidationItem] = []

    validate_managed_mods(items, dirs)

    assert items[-1] == ValidationItem(WARN, f"Project Brutality archive has expected UZDoom root files: {alias}")


def manifest_path(dirs: Dirs) -> Path:
    return dirs.doomrunner_config / "preset-manifest.json"


def test_a_missing_preset_manifest_fails(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    items: list[ValidationItem] = []

    assert validate_preset_manifest(items, dirs) is None
    assert items == [ValidationItem(FAIL, f"Preset manifest missing: {manifest_path(dirs)}")]


def test_an_unparsable_preset_manifest_fails_once(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    manifest_path(dirs).write_text("[]", encoding="utf-8")
    items: list[ValidationItem] = []

    assert validate_preset_manifest(items, dirs) is None
    assert items == [ValidationItem(FAIL, f"Preset manifest JSON must be an object: {manifest_path(dirs)}")]


def test_a_preset_manifest_with_a_bad_structure_fails(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    manifest_path(dirs).write_text("{}", encoding="utf-8")
    items: list[ValidationItem] = []

    assert validate_preset_manifest(items, dirs) is None
    assert items[0] == ValidationItem(PASS, f"Preset manifest JSON is valid: {manifest_path(dirs)}")
    assert len(items) == 2
    assert items[1].level == FAIL
    assert items[1].message.startswith(f"Preset manifest structure is invalid: {manifest_path(dirs)}: Preset manifest")


def test_a_valid_preset_manifest_is_returned(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    manifest = make_doomrunner_manifest(dirs, make_doomrunner_preset(dirs, "Doom II", "classic"))
    manifest_path(dirs).write_text(json.dumps(manifest.model_dump(mode="json")), encoding="utf-8")
    items: list[ValidationItem] = []

    assert validate_preset_manifest(items, dirs) == manifest
    assert items == [ValidationItem(PASS, f"Preset manifest JSON is valid: {manifest_path(dirs)}")]


def optional_mod_items(items: list[ValidationItem]) -> list[ValidationItem]:
    return items[:2]


def test_optional_mod_presets_need_a_doom_iwad(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    (dirs.iwads / "heretic.wad").write_bytes(b"iwad")
    manifest = make_doomrunner_manifest(dirs, make_doomrunner_preset(dirs, "Brutal Doom", "brutal"))
    items: list[ValidationItem] = []

    validate_preset_references(items, manifest, dirs)

    assert optional_mod_items(items) == [
        ValidationItem(FAIL, "Optional Brutal Doom preset cannot be used because no Doom IWAD is available"),
        ValidationItem(WARN, "Optional Project Brutality preset omitted because no Doom IWAD is available"),
    ]


def test_optional_mod_presets_follow_their_installed_mods(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    (dirs.iwads / "doom.wad").write_bytes(b"iwad")
    (dirs.brutal / "brutal-doom.pk3").write_bytes(b"pk3")
    (dirs.project_brutality / "project-brutality.pk3").write_bytes(b"pk3")
    manifest = make_doomrunner_manifest(dirs, make_doomrunner_preset(dirs, "Brutal Doom", "brutal"))
    items: list[ValidationItem] = []

    validate_preset_references(items, manifest, dirs)

    assert optional_mod_items(items) == [
        ValidationItem(PASS, f"Preset manifest includes Brutal Doom preset: {manifest_path(dirs)}"),
        ValidationItem(FAIL, f"Preset manifest includes Project Brutality preset: {manifest_path(dirs)}"),
    ]


def test_optional_mod_presets_without_their_mods(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    manifest = make_doomrunner_manifest(dirs, make_doomrunner_preset(dirs, "Project Brutality", "project-brutality"))
    items: list[ValidationItem] = []

    validate_preset_references(items, manifest, dirs)

    assert optional_mod_items(items) == [
        ValidationItem(WARN, f"Optional Brutal Doom preset omitted because mod alias is missing: {dirs.brutal / 'brutal-doom.pk3'}"),
        ValidationItem(
            FAIL,
            "Preset manifest includes Project Brutality preset but mod alias is missing: "
            f"{dirs.project_brutality / 'project-brutality.pk3'}",
        ),
    ]


def test_preset_references_are_checked_for_each_path(tmp_path: Path) -> None:
    dirs = make_dirs(tmp_path)
    mod = dirs.pwads / "map.wad"
    missing_mod = dirs.pwads / "gone.wad"
    mod.write_bytes(b"pwad")
    preset = make_doomrunner_preset(dirs, "Doom II", "classic", files=(mod, missing_mod))
    preset.iwad.write_bytes(b"iwad")
    preset.autoexec.parent.mkdir(parents=True)
    preset.autoexec.write_text("", encoding="utf-8")
    items: list[ValidationItem] = []

    validate_preset_references(items, make_doomrunner_manifest(dirs, preset), dirs)

    assert items[2:] == [
        ValidationItem(PASS, f"Preset Doom II references existing iwad: {preset.iwad}"),
        ValidationItem(FAIL, f"Preset Doom II references existing config: {preset.config}"),
        ValidationItem(PASS, f"Preset Doom II references existing autoexec: {preset.autoexec}"),
        ValidationItem(FAIL, f"Preset Doom II references existing launcher: {preset.launcher}"),
        ValidationItem(PASS, f"Preset Doom II mod file reference: {mod}"),
        ValidationItem(FAIL, f"Preset Doom II mod file reference: {missing_mod}"),
    ]
