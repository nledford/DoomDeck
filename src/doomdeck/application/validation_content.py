"""Validation of installed WADs, managed mods and the preset manifest."""
from __future__ import annotations

from pathlib import Path

from doomdeck.application.presets import choose_default_preset_iwad
from doomdeck.application.validation_items import (
    add_validation_item,
    read_json_object_for_validation,
)
from doomdeck.domain.games import GAMES
from doomdeck.domain.models import Dirs, DoomDeckError, ValidationItem
from doomdeck.domain.mods import BRUTAL_DOOM_MOD, PROJECT_BRUTALITY_MOD
from doomdeck.domain.presets import PresetManifest, parse_preset_manifest
from doomdeck.domain.wads import IWAD_CANONICAL_NAMES
from doomdeck.infrastructure.archives import zip_contains_markers

BRUTAL_DOOM_ALIAS = BRUTAL_DOOM_MOD.alias
PROJECT_BRUTALITY_ALIAS = PROJECT_BRUTALITY_MOD.alias


def validate_wads(items: list[ValidationItem], dirs: Dirs) -> None:
    copied_iwads = sorted(
        p.name
        for p in dirs.iwads.glob("*")
        if p.is_file() and p.name.lower() in IWAD_CANONICAL_NAMES
    )
    if copied_iwads:
        add_validation_item(items, "PASS", f"IWADs present: {', '.join(copied_iwads)}")
    else:
        add_validation_item(items, "FAIL", f"No IWADs found in {dirs.iwads}")
    installed = {name.casefold() for name in copied_iwads}
    for game in GAMES:
        missing = [name for name in game.requires if name not in installed]
        if missing and any(name in installed for name in game.iwads):
            add_validation_item(items, "WARN", f"{game.name} requires base game files: {', '.join(missing)}")

    addon_wads = sorted(p.name for pattern in ["*.WAD", "*.wad"] for p in dirs.pwads.glob(pattern))
    if addon_wads:
        sample = ", ".join(addon_wads[:8])
        suffix = "" if len(addon_wads) <= 8 else f", ... ({len(addon_wads)} total)"
        add_validation_item(items, "PASS", f"Add-on WADs present in {dirs.pwads}: {sample}{suffix}")
    else:
        add_validation_item(items, "WARN", f"No add-on WADs found in {dirs.pwads}")


def validate_managed_mods(items: list[ValidationItem], dirs: Dirs) -> None:
    brutal_alias = dirs.brutal / BRUTAL_DOOM_ALIAS
    add_validation_item(
        items,
        "PASS" if brutal_alias.exists() else "WARN",
        f"Brutal Doom alias exists for Brutal presets: {brutal_alias}",
    )
    if brutal_alias.exists():
        brutal_metadata = dirs.brutal / "brutal-doom.json"
        add_validation_item(
            items,
            "PASS" if brutal_metadata.exists() else "WARN",
            f"Brutal Doom managed update metadata exists: {brutal_metadata}",
        )
    project_brutality_alias = dirs.project_brutality / PROJECT_BRUTALITY_ALIAS
    add_validation_item(
        items,
        "PASS" if project_brutality_alias.exists() else "WARN",
        f"Project Brutality alias exists for Project Brutality preset: {project_brutality_alias}",
    )
    if project_brutality_alias.exists():
        project_brutality_metadata = dirs.project_brutality / "project-brutality.json"
        add_validation_item(
            items,
            "PASS" if project_brutality_metadata.exists() else "WARN",
            f"Project Brutality managed update metadata exists: {project_brutality_metadata}",
        )
        markers_ok = zip_contains_markers(project_brutality_alias, {"zscript.zc", "gameinfo.txt"})
        add_validation_item(
            items,
            "PASS" if markers_ok else "WARN",
            f"Project Brutality archive has expected UZDoom root files: {project_brutality_alias}",
        )


def validate_preset_manifest(items: list[ValidationItem], dirs: Dirs) -> PresetManifest | None:
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    if not manifest_path.exists():
        add_validation_item(items, "FAIL", f"Preset manifest missing: {manifest_path}")
        return None
    parsed = read_json_object_for_validation(items, manifest_path, "Preset manifest JSON")
    if parsed is None:
        return None
    try:
        return parse_preset_manifest(parsed)
    except DoomDeckError as exc:
        add_validation_item(items, "FAIL", f"Preset manifest structure is invalid: {manifest_path}: {exc}")
        return None


def validate_preset_references(items: list[ValidationItem], manifest: PresetManifest, dirs: Dirs) -> None:
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    doom_available = choose_default_preset_iwad(dirs) is not None
    _validate_optional_mod_preset(items, manifest, manifest_path, "Brutal Doom", dirs.brutal / BRUTAL_DOOM_ALIAS, doom_available)
    _validate_optional_mod_preset(
        items,
        manifest,
        manifest_path,
        "Project Brutality",
        dirs.project_brutality / PROJECT_BRUTALITY_ALIAS,
        doom_available,
    )
    for preset in manifest.presets:
        for key, path in [
            ("iwad", preset.iwad),
            ("config", preset.config),
            ("autoexec", preset.autoexec),
            ("launcher", preset.launcher),
        ]:
            add_validation_item(items, "PASS" if path.exists() else "FAIL", f"Preset {preset.name} references existing {key}: {path}")
        for p in preset.files:
            level = "PASS" if p.exists() else "FAIL"
            add_validation_item(items, level, f"Preset {preset.name} mod file reference: {p}")


def _validate_optional_mod_preset(
    items: list[ValidationItem],
    manifest: PresetManifest,
    manifest_path: Path,
    preset_name: str,
    mod_alias: Path,
    doom_available: bool,
) -> None:
    has_preset = any(preset.name == preset_name for preset in manifest.presets)
    if not doom_available:
        add_validation_item(
            items, "FAIL" if has_preset else "WARN",
            f"Optional {preset_name} preset {'cannot be used' if has_preset else 'omitted'} because no Doom IWAD is available",
        )
    elif mod_alias.exists():
        add_validation_item(items, "PASS" if has_preset else "FAIL", f"Preset manifest includes {preset_name} preset: {manifest_path}")
    elif has_preset:
        add_validation_item(items, "FAIL", f"Preset manifest includes {preset_name} preset but mod alias is missing: {mod_alias}")
    else:
        add_validation_item(items, "WARN", f"Optional {preset_name} preset omitted because mod alias is missing: {mod_alias}")
