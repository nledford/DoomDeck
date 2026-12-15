from __future__ import annotations

from pathlib import Path

import pytest
from fakes import FakeClock

from doomdeck.application.doomrunner import (
    build_doomrunner_iwad_entries,
    build_doomrunner_options,
)
from doomdeck.application.presets import build_preset_manifest
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.proton import build_uzdoom_launch_options, proton_windows_path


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

    manifest = build_preset_manifest(dirs, brutal, project, FakeClock())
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

    manifest = build_preset_manifest(dirs, None, None, FakeClock())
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
    manifest = build_preset_manifest(dirs, None, None, FakeClock())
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

    manifest = build_preset_manifest(dirs, None, None, FakeClock())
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
    launch = build_uzdoom_launch_options(preset.model_dump(mode="json"))
    assert f'-iwad "{proton_windows_path(preset.iwad)}"' in launch
    assert "-file" not in launch


def test_game_preset_and_iwad_list_use_existing_case_variant(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    iwad = dirs.iwads / "heretic.wad"
    iwad.write_text("", encoding="utf-8")

    manifest = build_preset_manifest(dirs, None, None, FakeClock())
    assert next(preset for preset in manifest.presets if preset.name == "Heretic").iwad == iwad
    assert proton_windows_path(iwad) in {entry["path"] for entry in build_doomrunner_iwad_entries(dirs)}
