"""Inspect and validate generated Doom Runner options for launchability."""
from __future__ import annotations

import dataclasses
import shlex
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from doomdeck.application.doomrunner import doomrunner_options_paths
from doomdeck.application.validation_items import (
    add_validation_item,
    read_json_object_for_validation,
)
from doomdeck.domain.doomrunner import DOOMRUNNER_ENGINE_ID
from doomdeck.domain.models import Dirs, ValidationItem, ValidationLevel
from doomdeck.domain.proton import proton_linux_path


@dataclasses.dataclass(frozen=True)
class DoomRunnerOptionsInspection:
    engine_ok: bool
    iwad_ok: bool
    launchable_preset_ok: bool
    resolved_preset_names: tuple[str, ...]
    steam_deck_resolution_ok: bool


def inspect_doomrunner_options(live_options: Mapping[str, Any], deck: bool = True) -> DoomRunnerOptionsInspection:
    engine_list = _section_list(live_options, "engines", "engine_list")
    engines = {
        str(engine.get("id")): engine
        for engine in engine_list
        if isinstance(engine, dict) and bool(engine.get("id")) and _path_exists(engine.get("path"))
    }
    engine_ok = DOOMRUNNER_ENGINE_ID in engines

    iwad_list = _section_list(live_options, "IWADs", "IWAD_list")
    iwad_ok = any(isinstance(iwad, dict) and _path_exists(iwad.get("path")) for iwad in iwad_list)

    live_presets = live_options.get("presets", [])
    if not isinstance(live_presets, list):
        live_presets = []
    launchable_preset_ok = any(
        isinstance(preset, dict) and preset.get("selected_engine") == DOOMRUNNER_ENGINE_ID and preset.get("selected_IWAD")
        for preset in live_presets
    )
    resolved_preset_names = tuple(_resolved_generated_preset_names(live_presets, engines))

    video_options = live_options.get("video_options", {})
    if not isinstance(video_options, dict):
        video_options = {}
    steam_deck_resolution_ok = all(
        type(video_options.get(key)) is int and video_options[key] >= 0
        for key in ("resolution_x", "resolution_y")
    ) and (
        "monitor_idx" not in video_options
        or (type(video_options["monitor_idx"]) is int and video_options["monitor_idx"] >= 0)
    )

    return DoomRunnerOptionsInspection(
        engine_ok=engine_ok,
        iwad_ok=iwad_ok,
        launchable_preset_ok=launchable_preset_ok,
        resolved_preset_names=resolved_preset_names,
        steam_deck_resolution_ok=steam_deck_resolution_ok,
    )


def _section_list(options: Mapping[str, Any], section_name: str, list_name: str) -> list[Any]:
    section = options.get(section_name, {})
    if not isinstance(section, dict):
        return []
    value = section.get(list_name, [])
    return value if isinstance(value, list) else []


def _path_exists(value: object) -> bool:
    """Whether a Doom Runner path entry names an existing file; a missing or empty entry names none."""
    return bool(value) and proton_linux_path(str(value)).exists()


def _resolved_generated_preset_names(live_presets: list[Any], engines: Mapping[str, Mapping[str, Any]]) -> list[str]:
    names: list[str] = []
    for preset in live_presets:
        if not isinstance(preset, dict):
            continue
        selected_engine = str(preset.get("selected_engine", ""))
        if selected_engine not in engines:
            continue
        if not _path_exists(preset.get("selected_IWAD")):
            continue
        mods = preset.get("mods", [])
        if isinstance(mods, list) and any(
            isinstance(mod, dict) and mod.get("checked", True) and not _path_exists(mod.get("path"))
            for mod in mods
        ):
            continue
        if not _additional_args_paths_exist(str(preset.get("additional_args", ""))):
            continue
        names.append(str(preset.get("name", "")).strip() or "<unnamed>")
    return names


def _additional_args_paths_exist(additional_args: str) -> bool:
    try:
        tokens = shlex.split(additional_args)
    except ValueError:
        return False
    for option in ["-config", "+exec"]:
        if option not in tokens:
            return False
        index = tokens.index(option) + 1
        if index >= len(tokens) or not proton_linux_path(tokens[index]).exists():
            return False
    return True


def validate_doomrunner_live_options(items: list[ValidationItem], dirs: Dirs, *, deck: bool) -> None:
    live_options_path = doomrunner_options_paths(dirs)[0]
    validate_doomrunner_options_path(items, dirs, live_options_path, "Doom Runner generated", missing_level="FAIL", deck=deck)


def validate_doomrunner_options_path(
    items: list[ValidationItem],
    dirs: Dirs,
    live_options_path: Path,
    label: str,
    *,
    missing_level: ValidationLevel | str,
    deck: bool,
) -> None:
    if live_options_path.exists():
        live_options = read_json_object_for_validation(items, live_options_path, f"{label} options JSON")
        if live_options is None:
            return
        inspection = inspect_doomrunner_options(live_options, deck)
        add_validation_item(items, "PASS" if inspection.engine_ok else "FAIL", f"{label} config has usable UZDoom engine: {live_options_path}")
        add_validation_item(items, "PASS" if inspection.iwad_ok else "FAIL", f"{label} config has IWAD entries: {live_options_path}")
        add_validation_item(items, "PASS" if inspection.launchable_preset_ok else "FAIL", f"{label} config has launchable presets: {live_options_path}")
        resolved_presets = inspection.resolved_preset_names
        add_validation_item(
            items,
            "PASS" if resolved_presets else "FAIL",
            f"{label} config resolves UZDoom launch paths for presets: {', '.join(resolved_presets) if resolved_presets else live_options_path}",
        )
        resolution = "Steam Deck resolution" if deck else "valid resolution settings"
        add_validation_item(items, "PASS" if inspection.steam_deck_resolution_ok else "FAIL", f"{label} config uses {resolution}: {live_options_path}")
    else:
        add_validation_item(items, missing_level, f"{label} options missing: {live_options_path}")
