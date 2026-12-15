"""Generate DoomDeck preset launchers and manifest metadata."""
from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from pathlib import Path

from doomdeck.application.content_groups import (
    content_group_document,
    content_groups_from_manifest,
)
from doomdeck.application.doomrunner import doomrunner_options_paths
from doomdeck.application.ports import Clock, Workspace
from doomdeck.application.presets import build_preset_manifest
from doomdeck.domain.models import Dirs, DoomDeckError
from doomdeck.domain.presets import PresetManifest, parse_preset_manifest


def shell_quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def is_generated_preset_launcher(path: Path) -> bool:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return (
        (
            "UZDOOM=" in text
            and "IWAD=" in text
            and 'exec "$UZDOOM" -noautoload -iwad "$IWAD"' in text
        )
        or "DOOMDECK_WINDOWS_PROTON_PRESET=" in text
    )


def remove_stale_generated_launchers(dirs: Dirs, keep_launchers: set[Path], workspace: Workspace, logger: logging.Logger) -> None:
    keep = {path.resolve() for path in keep_launchers if path.exists()}
    keep.add((dirs.launchers / "doom-runner.sh").resolve())
    for script in sorted(dirs.launchers.glob("*.sh")):
        try:
            resolved = script.resolve()
        except FileNotFoundError:
            continue
        if resolved in keep or not is_generated_preset_launcher(script):
            continue
        workspace.backup(script, label=script.name)
        logger.info("Remove stale generated launcher: %s", script)
        workspace.remove(script)


def write_launchers_and_manifest(
    dirs: Dirs,
    brutal_path: Path | None,
    project_brutality_path: Path | None,
    workspace: Workspace,
    logger: logging.Logger,
    *,
    clock: Clock,
) -> PresetManifest:
    manifest = build_preset_manifest(dirs, brutal_path, project_brutality_path, clock)
    written_launchers: set[Path] = set()
    for preset in manifest.presets:
        launcher = preset.launcher
        written_launchers.add(launcher)
        missing_guard = ""
        if preset.files:
            missing_hint = preset.missing_hint or "Install the required mod file, then rerun this launcher."
            for file_path in preset.files:
                missing_guard += f"if [[ ! -f {shell_quote(str(file_path))} ]]; then\n"
                missing_guard += f"  echo 'Missing required mod file: '{shell_quote(str(file_path))} >&2\n"
                missing_guard += f"  echo {shell_quote(missing_hint)} >&2\n"
                missing_guard += "  exit 2\nfi\n"
        content = f"""#!/usr/bin/env bash
set -euo pipefail
DOOMDECK_WINDOWS_PROTON_PRESET={shell_quote(preset.name)}
if [[ ! -f {shell_quote(str(preset.iwad))} ]]; then
  echo 'Missing IWAD: '{shell_quote(str(preset.iwad))} >&2
  exit 1
fi
{missing_guard}echo "Open the Steam shortcut 'Doom Runner' and select preset '$DOOMDECK_WINDOWS_PROTON_PRESET'." >&2
exit 2
"""
        workspace.write_text(launcher, content, mode=0o755)

    remove_stale_generated_launchers(dirs, written_launchers, workspace, logger)
    manifest = manifest.with_content_groups(write_content_group_metadata(dirs, manifest, workspace, logger))
    write_preset_manifest(dirs, manifest, workspace, logger)
    return manifest


def write_preset_manifest(dirs: Dirs, manifest: PresetManifest, workspace: Workspace, logger: logging.Logger) -> None:
    """Write the manifest, leaving the file alone when only `generated_at` would change."""
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    previous = read_existing_preset_manifest(dirs)
    if previous is not None:
        unchanged = _preset_manifest_text(manifest.model_copy(update={"generated_at": previous.generated_at}))
        if manifest_path.read_text(encoding="utf-8") == unchanged:
            logger.info("Preset manifest already current: %s", manifest_path)
            return
    workspace.write_text(manifest_path, _preset_manifest_text(manifest))


def _preset_manifest_text(manifest: PresetManifest) -> str:
    return json.dumps(manifest.model_dump(mode="json"), indent=2) + "\n"


def read_existing_preset_manifest(dirs: Dirs) -> PresetManifest | None:
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    if not manifest_path.exists():
        return None
    try:
        return parse_preset_manifest(json.loads(manifest_path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, OSError, DoomDeckError):
        return None


def write_content_group_metadata(
    dirs: Dirs,
    manifest: PresetManifest | None,
    workspace: Workspace,
    logger: logging.Logger,
) -> dict[str, list[dict[str, object]]]:
    content_groups = content_groups_from_manifest(dirs, manifest)
    document = content_group_document(dirs, content_groups)
    workspace.write_text(dirs.doomrunner_config / "content-groups.json", json.dumps(document, indent=2) + "\n")
    return content_groups


def refresh_existing_doomrunner_content_groups(
    dirs: Dirs,
    groups: object,
    workspace: Workspace,
    logger: logging.Logger,
    *,
    extra_options_paths: Iterable[Path] = (),
) -> None:
    for options_path in dict.fromkeys([*doomrunner_options_paths(dirs), *extra_options_paths]):
        if not options_path.exists():
            continue
        try:
            options = json.loads(options_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            logger.warning("Could not refresh Doom Runner content groups in invalid options JSON: %s", options_path)
            continue
        if not isinstance(options, dict):
            logger.warning("Could not refresh Doom Runner content groups in non-object options JSON: %s", options_path)
            continue
        if options.get("content_groups") == groups:
            logger.info("Doom Runner content groups already current: %s", options_path)
            continue
        workspace.backup(options_path, label=f"doomrunner-content-groups-{options_path.parent.parent.name}.json")
        options["content_groups"] = groups
        workspace.write_text(options_path, json.dumps(options, indent=4) + "\n")
