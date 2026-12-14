"""Domain models and layout helpers for DoomDeck."""
from __future__ import annotations

from .deck import STEAM_DECK_HEIGHT, STEAM_DECK_TARGET_FPS, STEAM_DECK_WIDTH
from .doomrunner import (
    DoomRunnerEngine,
    DoomRunnerIWAD,
    DoomRunnerMod,
    DoomRunnerOptions,
    DoomRunnerPreset,
    DoomRunnerPresetPaths,
)
from .downloads import DownloadPolicy, DownloadVerification
from .models import (
    Dirs,
    DoomDeckError,
    GitHubAsset,
    ModDBDownload,
    SteamInfo,
    ValidationItem,
    ValidationLevel,
)
from .mods import (
    BRUTAL_DOOM_MOD,
    PROJECT_BRUTALITY_MOD,
    InstalledModMetadata,
    ManagedMod,
    ModSource,
)
from .paths import all_managed_dirs, build_dirs, expand_path
from .presets import EngineSpec, Preset, PresetManifest
from .wads import DOOMRUNNER_IWAD_DISPLAY_NAMES, IWAD_CANONICAL_NAMES, iwad_dest_name

__all__ = [
    "BRUTAL_DOOM_MOD",
    "DOOMRUNNER_IWAD_DISPLAY_NAMES",
    "IWAD_CANONICAL_NAMES",
    "PROJECT_BRUTALITY_MOD",
    "STEAM_DECK_HEIGHT",
    "STEAM_DECK_TARGET_FPS",
    "STEAM_DECK_WIDTH",
    "Dirs",
    "DoomDeckError",
    "DoomRunnerEngine",
    "DoomRunnerIWAD",
    "DoomRunnerMod",
    "DoomRunnerOptions",
    "DoomRunnerPreset",
    "DoomRunnerPresetPaths",
    "DownloadPolicy",
    "DownloadVerification",
    "EngineSpec",
    "GitHubAsset",
    "InstalledModMetadata",
    "ManagedMod",
    "ModDBDownload",
    "ModSource",
    "Preset",
    "PresetManifest",
    "SteamInfo",
    "ValidationItem",
    "ValidationLevel",
    "all_managed_dirs",
    "build_dirs",
    "expand_path",
    "iwad_dest_name",
]
