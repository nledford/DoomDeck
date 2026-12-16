"""Helpers shared by the pytest-bdd feature step modules."""
from __future__ import annotations

import contextlib
import io
import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from doomdeck import cli
from doomdeck.application.doomrunner import doomrunner_options_paths
from doomdeck.domain.models import SteamInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.binary_vdf import BKV_OBJECT
from doomdeck.infrastructure.steam_shortcuts import (
    get_bkv_str,
    load_shortcuts,
    shortcut_entries,
)

FEATURES_DIR = Path(__file__).parent.parent / "features"
LOGGER = logging.getLogger("test")
STEAM_USER_ID = "123"
USER_UZDOOM_SETTINGS = "; my UZDoom settings\n[GlobalSettings]\nvid_defwidth=1280\n"


def managed_dirs(context: dict[str, Any]):
    """Return the managed DoomDeck directories for the scenario root."""
    return build_dirs(context["root"])


def steam_shortcuts_path(context: dict[str, Any]) -> Path:
    """Return the scenario Steam user's shortcuts.vdf path."""
    return context["steam_root"] / "userdata" / STEAM_USER_ID / "config" / "shortcuts.vdf"


def scenario_steam(context: dict[str, Any]) -> SteamInfo:
    """Discover the scenario's Steam library the way the CLI does."""
    return cli.discover_steam(cli.SteamDiscoverySettings(str(context["steam_root"]), STEAM_USER_ID), LOGGER)


def prepare_steam_library_with_doom(context: dict[str, Any]) -> None:
    """Create a Steam library where the user owns DOOM + DOOM II."""
    steam_root = context["steam_root"]
    app_dir = steam_root / "steamapps" / "common" / "DOOM + DOOM II"
    (app_dir / "rerelease" / "base").mkdir(parents=True, exist_ok=True)
    (app_dir / "rerelease" / "base" / "doom2.wad").write_bytes(b"iwad")
    (steam_root / "steamapps").mkdir(parents=True, exist_ok=True)
    (steam_root / "steamapps" / "appmanifest_2280.acf").write_text(
        '"AppState"\n{\n    "appid" "2280"\n    "installdir" "DOOM + DOOM II"\n}\n',
        encoding="utf-8",
    )
    steam_shortcuts_path(context).parent.mkdir(parents=True, exist_ok=True)


def prepare_installable_tools(context: dict[str, Any]) -> None:
    """Put Doom Runner, UZDoom, and Brutal Doom where install reuses them without downloads."""
    dirs = managed_dirs(context)
    for directory, filename, content in (
        (dirs.doomrunner, "DoomRunner.exe", b"doomrunner"),
        (dirs.uzdoom, "uzdoom.exe", b"uzdoom"),
        (dirs.brutal, "brutal-doom.pk3", b"brutal"),
    ):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / filename).write_bytes(content)


def run_cli(context: dict[str, Any], *argv: str) -> None:
    """Run DoomDeck with `argv`, keeping its exit code and standard error output in the scenario context."""
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        context["exit_code"] = cli.main(list(argv))
    context["stderr"] = stderr.getvalue()


def install_argv(context: dict[str, Any], extra_args: Sequence[str] = ()) -> list[str]:
    """Return the `doomdeck install` arguments for the scenario's managed folder and Steam library."""
    context["monkeypatch"].setattr(cli, "detect_steamos", lambda: (True, "SteamOS test fixture"))
    return [
            "install",
            "--device",
            context.get("device", "deck"),
            "--root",
            str(context["root"]),
            "--steam-root",
            str(context["steam_root"]),
            "--steam-user-id",
            STEAM_USER_ID,
            "--skip-downloads",
            "--skip-project-brutality",
            "--allow-steam-running",
            *context.get("graphics_args", []),
            *(arg for path in context.get("game_dirs", []) for arg in ("--game-dir", str(path))),
            *context.get("install_args", []),
            *extra_args,
        ]


def run_install(context: dict[str, Any], extra_args: Sequence[str] = ()) -> None:
    """Run `doomdeck install` against the scenario's managed folder and Steam library."""
    result = cli.main(install_argv(context, extra_args))
    context["install_result"] = result
    assert result == 0


def shortcut_names(context: dict[str, Any]) -> list[str]:
    """Return the app names of the scenario Steam user's shortcuts."""
    shortcuts = shortcut_entries(load_shortcuts(steam_shortcuts_path(context)))
    return [
        get_bkv_str(value.value, "appname", "AppName")
        for value in shortcuts.values()
        if value.type_code == BKV_OBJECT
    ]


def doomrunner_options(context: dict[str, Any]) -> dict[str, Any]:
    """Return the Doom Runner options DoomDeck generated in the managed folder."""
    path = doomrunner_options_paths(managed_dirs(context))[0]
    return json.loads(path.read_text(encoding="utf-8"))


def uzdoom_settings(context: dict[str, Any], profile: str = "modern") -> dict[str, str]:
    """Return the [GlobalSettings] values of a UZDoom profile's config."""
    ini = managed_dirs(context).uzdoom_config / profile / "uzdoom.ini"
    settings: dict[str, str] = {}
    in_global = False
    for line in ini.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_global = stripped[1:-1].strip().lower() == "globalsettings"
        elif in_global and "=" in stripped and not stripped.startswith((";", "#")):
            key, value = stripped.split("=", 1)
            settings[key.strip().lower()] = value.strip()
    return settings


def file_snapshot(*roots: Path, exclude: Sequence[Path] = ()) -> dict[Path, bytes]:
    """Return the bytes of every file under the roots, skipping excluded files and directories."""
    return {
        path: path.read_bytes()
        for root in roots
        for path in sorted(root.rglob("*"))
        if path.is_file() and not any(path == item or item in path.parents for item in exclude)
    }
