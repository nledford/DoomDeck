"""Installation validation: runs the per-area checks and builds the report."""
from __future__ import annotations

import dataclasses
import json
import logging
from pathlib import Path

from doomdeck.application.doomrunner_validation import validate_doomrunner_live_options
from doomdeck.application.graphics import graphics_plan, load_graphics_state
from doomdeck.application.ports import SteamLibrary
from doomdeck.application.steam_discovery import detect_steamos
from doomdeck.application.validation_content import (
    validate_managed_mods,
    validate_preset_manifest,
    validate_preset_references,
    validate_wads,
)
from doomdeck.application.validation_files import (
    ShellSyntaxChecker,
    SteamOSDetector,
    validate_backups,
    validate_environment,
    validate_shell_scripts,
    validate_tool_executables,
)
from doomdeck.application.validation_items import (
    add_validation_item,
    format_validation_report,
    validation_has_failures,
)
from doomdeck.application.validation_steam import (
    validate_steam,
    validate_steam_input_profile,
)
from doomdeck.application.validation_uzdoom import validate_uzdoom_configs
from doomdeck.domain.device import DeviceProfile
from doomdeck.domain.models import (
    Dirs,
    DoomDeckError,
    SteamInfo,
    ValidationItem,
    ValidationLevel,
)
from doomdeck.infrastructure.processes import run_command

__all__ = [
    "APPID_DOOM_PLUS_DOOM_II",
    "InstallationValidator",
    "ShellSyntaxChecker",
    "SteamOSDetector",
    "add_validation_item",
    "format_validation_report",
    "validate_installation",
    "validation_has_failures",
]

APPID_DOOM_PLUS_DOOM_II = "2280"


@dataclasses.dataclass(frozen=True)
class InstallationValidator:
    """Validate a managed DoomDeck installation without depending on the CLI."""

    steamos_detector: SteamOSDetector
    shell_syntax_checker: ShellSyntaxChecker
    steam_library: SteamLibrary
    steam_appid: str = APPID_DOOM_PLUS_DOOM_II
    deck: bool = True

    def validate(self, dirs: Dirs, steam: SteamInfo) -> list[ValidationItem]:
        items: list[ValidationItem] = []
        validate_environment(items, dirs, self.steamos_detector)
        validate_tool_executables(items, dirs)
        validate_wads(items, dirs)
        validate_managed_mods(items, dirs)
        manifest = validate_preset_manifest(items, dirs)
        if manifest is not None:
            validate_preset_references(items, manifest, dirs)
        validate_uzdoom_configs(items, dirs, deck=self.deck)
        if self.deck:
            validate_steam_input_profile(items, dirs, self.steam_library)
        validate_doomrunner_live_options(items, dirs, deck=self.deck)
        validate_shell_scripts(items, dirs, self.shell_syntax_checker)
        validate_steam(items, dirs, steam, steam_library=self.steam_library, steam_appid=self.steam_appid, deck=self.deck)
        validate_backups(items, dirs)
        return items


def validate_installation(
    dirs: Dirs,
    steam: SteamInfo,
    logger: logging.Logger,
    *,
    dry_run: bool,
    steam_library: SteamLibrary,
    device: DeviceProfile | None = None,
    steamos_detector: SteamOSDetector = detect_steamos,
) -> list[ValidationItem]:
    """Validate the managed setup; a dry run skips running `bash -n` on launchers and treats them as valid."""
    def shell_syntax_checker(script: Path) -> bool:
        return run_command(["bash", "-n", str(script)], logger, dry_run=dry_run, timeout=10).returncode == 0

    if device is None:
        device = _load_device_profile(dirs.configs / "device.json")

    validator = InstallationValidator(
        deck=device.deck,
        steamos_detector=steamos_detector,
        shell_syntax_checker=shell_syntax_checker,
        steam_library=steam_library,
    )
    items = validator.validate(dirs, steam)
    items.insert(0, ValidationItem(ValidationLevel.PASS, f"Device profile: {device.mode} ({device.evidence})"))
    graphics = load_graphics_state(dirs.configs / "graphics.json")
    if graphics:
        for entry in graphics_plan(graphics, False):
            items.append(ValidationItem(ValidationLevel.PASS, f"Saved graphics: {entry}"))
    return items


def _load_device_profile(path: Path) -> DeviceProfile:
    if not path.exists():
        return DeviceProfile(mode="deck", evidence="legacy installation")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        mode = data["mode"]
        evidence = data["evidence"]
        if mode not in {"deck", "handheld", "desktop", "unknown"} or not isinstance(evidence, str):
            raise ValueError("invalid device profile")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DoomDeckError(f"Invalid device profile: {path}: {exc}") from exc
    return DeviceProfile(mode=mode, evidence=evidence)
