"""Build DoomDeck preset manifests from managed domain state."""
from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Any, Optional

from doomdeck.application.content_groups import content_groups_from_manifest
from doomdeck.application.wads import find_managed_iwad
from doomdeck.domain.games import GAMES
from doomdeck.domain.models import Dirs
from doomdeck.domain.mods import BRUTAL_DOOM_MOD, PROJECT_BRUTALITY_MOD
from doomdeck.domain.presets import EngineSpec, Preset, PresetManifest
from doomdeck.domain.wads import DEFAULT_PRESET_IWADS


def choose_default_preset_iwad(dirs: Dirs) -> Optional[Path]:
    for iwad_name in DEFAULT_PRESET_IWADS:
        iwad_path = find_managed_iwad(dirs.iwads, iwad_name)
        if iwad_path:
            return iwad_path
    return None


def _existing_mod_path(explicit_path: Optional[Path], fallback_path: Path) -> Optional[Path]:
    path = explicit_path or fallback_path
    return path if path.exists() else None


def build_preset_manifest_model(dirs: Dirs, brutal_path: Optional[Path], project_brutality_path: Optional[Path]) -> PresetManifest:
    presets: list[Preset] = []
    default_iwad = choose_default_preset_iwad(dirs)
    if default_iwad:
        brutal_mod = _existing_mod_path(brutal_path, BRUTAL_DOOM_MOD.alias_path(dirs.brutal))
        project_brutality_mod = _existing_mod_path(project_brutality_path, PROJECT_BRUTALITY_MOD.alias_path(dirs.project_brutality))
        presets.extend(
            [
                Preset(
                    name="Vanilla Doom",
                    category="Vanilla",
                    engine="UZDoom",
                    iwad=default_iwad,
                    config=dirs.uzdoom_config / "classic" / "uzdoom.ini",
                    autoexec=dirs.uzdoom_config / "classic" / "autoexec.cfg",
                    launcher=dirs.launchers / "Vanilla_Doom.sh",
                    notes="Classic-style UZDoom launch. Change the selected IWAD in Doom Runner to switch Doom, Doom II, TNT, or Plutonia.",
                ),
                Preset(
                    name="UZDoom",
                    category="UZDoom",
                    engine="UZDoom",
                    iwad=default_iwad,
                    config=dirs.uzdoom_config / "modern" / "uzdoom.ini",
                    autoexec=dirs.uzdoom_config / "modern" / "autoexec.cfg",
                    launcher=dirs.launchers / "UZDoom.sh",
                    notes="UZDoom without gameplay mods. Change the selected IWAD in Doom Runner to switch base games.",
                ),
            ]
        )
        if brutal_mod:
            presets.append(
                Preset(
                    name=BRUTAL_DOOM_MOD.name,
                    category=BRUTAL_DOOM_MOD.name,
                    engine="UZDoom",
                    iwad=default_iwad,
                    files=(brutal_mod,),
                    config=dirs.uzdoom_config / "brutal" / "uzdoom.ini",
                    autoexec=dirs.uzdoom_config / "brutal" / "autoexec.cfg",
                    launcher=dirs.launchers / "Brutal_Doom.sh",
                    missing_hint="Rerun install to check ModDB, or use --brutal-doom-file/--brutal-doom-url.",
                    notes=f"Requires mods/brutal-doom/{BRUTAL_DOOM_MOD.alias}. Change the selected IWAD in Doom Runner to switch base games.",
                )
            )
        if project_brutality_mod:
            presets.append(
                Preset(
                    name=PROJECT_BRUTALITY_MOD.name,
                    category=PROJECT_BRUTALITY_MOD.name,
                    engine="UZDoom",
                    iwad=default_iwad,
                    files=(project_brutality_mod,),
                    config=dirs.uzdoom_config / "project-brutality" / "uzdoom.ini",
                    autoexec=dirs.uzdoom_config / "project-brutality" / "autoexec.cfg",
                    launcher=dirs.launchers / "Project_Brutality.sh",
                    missing_hint="Rerun install to download Project Brutality, or use --project-brutality-file /path/to/Project_Brutality.pk3.",
                    notes="Downloads Project Brutality from GitHub and installs it as mods/project-brutality/project-brutality.pk3.",
                )
            )
    for game in GAMES:
        iwad = next(
            (path for name in game.iwads if (path := find_managed_iwad(dirs.iwads, name))),
            None,
        )
        if iwad is None or any(find_managed_iwad(dirs.iwads, name) is None for name in game.requires):
            continue
        profile = dirs.uzdoom_config / (game.profile or game.id)
        presets.append(
            Preset(
                name=game.name,
                category=game.name,
                engine="UZDoom",
                iwad=iwad,
                config=profile / "uzdoom.ini",
                autoexec=profile / "autoexec.cfg",
                launcher=dirs.launchers / f"{game.id}.sh",
                notes=f"Unmodded {game.name} launch.",
            )
        )
    manifest = PresetManifest(
        generated_at=_dt.datetime.now().isoformat(timespec="seconds"),
        root=dirs.root,
        engine=EngineSpec(
            name="UZDoom",
            executable=dirs.uzdoom / "uzdoom.exe",
            family="UZDoom/ZDoom",
            config_directory=dirs.uzdoom_config,
            data_directory=dirs.root,
        ),
        iwad_directory=dirs.iwads,
        pwad_directory=dirs.pwads,
        mod_directories={
            "brutal_doom": dirs.brutal,
            "project_brutality": dirs.project_brutality,
        },
        presets=tuple(presets),
    )
    return manifest.with_content_groups(content_groups_from_manifest(dirs, manifest.as_json_object()))


def build_preset_manifest(dirs: Dirs, brutal_path: Optional[Path], project_brutality_path: Optional[Path]) -> dict[str, Any]:
    return build_preset_manifest_model(dirs, brutal_path, project_brutality_path).as_json_object()
