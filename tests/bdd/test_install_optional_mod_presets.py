from __future__ import annotations

from typing import Any

from bdd_support import FEATURES_DIR, LOGGER
from bdd_support import managed_dirs as _dirs
from fakes import (
    FakeClock,
    file_workspace,
)
from pytest_bdd import given, scenarios, then, when

from doomdeck.application.doomrunner import (
    build_doomrunner_options,
)
from doomdeck.application.launchers import write_launchers_and_manifest
from doomdeck.application.uzdoom import write_uzdoom_configs
from doomdeck.domain.paths import all_managed_dirs
from doomdeck.domain.proton import proton_linux_path

scenarios(str(FEATURES_DIR / "install_optional_mod_presets.feature"))


@given("DoomDeck has a usable Doom II IWAD")
def doomdeck_has_doom2_iwad(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    dirs.iwads.mkdir(parents=True, exist_ok=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")


@given("Brutal Doom is not installed")
def brutal_doom_is_not_installed(bdd_context: dict[str, Any]) -> None:
    assert not (_dirs(bdd_context).brutal / "brutal-doom.pk3").exists()


@given("Project Brutality is not installed")
def project_brutality_is_not_installed(bdd_context: dict[str, Any]) -> None:
    assert not (_dirs(bdd_context).project_brutality / "project-brutality.pk3").exists()


@given("Brutal Doom is installed as a managed mod alias")
def brutal_doom_is_installed_as_alias(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    dirs.brutal.mkdir(parents=True, exist_ok=True)
    (dirs.brutal / "brutal-doom.pk3").write_bytes(b"brutal")


@when("DoomDeck generates DoomRunner presets")
def doomdeck_generates_doomrunner_presets(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    for directory in all_managed_dirs(dirs):
        directory.mkdir(parents=True, exist_ok=True)
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, LOGGER), LOGGER)
    brutal_path = dirs.brutal / "brutal-doom.pk3" if (dirs.brutal / "brutal-doom.pk3").exists() else None
    project_path = (
        dirs.project_brutality / "project-brutality.pk3"
        if (dirs.project_brutality / "project-brutality.pk3").exists()
        else None
    )
    manifest = write_launchers_and_manifest(dirs, brutal_path, project_path, file_workspace(dirs.backups, LOGGER), LOGGER, clock=FakeClock())
    bdd_context["manifest"] = manifest
    bdd_context["doomrunner_options"] = build_doomrunner_options(dirs, manifest)


@then("DoomRunner includes Vanilla Doom and UZDoom presets")
def doomrunner_includes_vanilla_and_uzdoom(bdd_context: dict[str, Any]) -> None:
    names = [preset["name"] for preset in bdd_context["doomrunner_options"]["presets"]]
    assert names == ["Vanilla Doom", "UZDoom"]


@then("DoomRunner does not include Brutal Doom or Project Brutality presets")
def doomrunner_omits_missing_mod_presets(bdd_context: dict[str, Any]) -> None:
    names = {preset["name"] for preset in bdd_context["doomrunner_options"]["presets"]}
    assert "Brutal Doom" not in names
    assert "Project Brutality" not in names


@then("DoomRunner includes the Brutal Doom preset")
def doomrunner_includes_brutal_doom(bdd_context: dict[str, Any]) -> None:
    names = {preset["name"] for preset in bdd_context["doomrunner_options"]["presets"]}
    assert "Brutal Doom" in names


@then("the preset references the managed Brutal Doom file")
def preset_references_managed_brutal_doom_file(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    preset = next(preset for preset in bdd_context["doomrunner_options"]["presets"] if preset["name"] == "Brutal Doom")
    checked_mods = [proton_linux_path(mod["path"]) for mod in preset["mods"] if mod["checked"]]
    assert checked_mods == [dirs.brutal / "brutal-doom.pk3"]
