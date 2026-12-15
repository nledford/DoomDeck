"""Steam shortcut and Proton compatibility orchestration."""
from __future__ import annotations

import dataclasses
import logging
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from doomdeck.application.ports import SteamLibrary, Workspace
from doomdeck.domain.models import Dirs, DoomDeckError, SteamInfo
from doomdeck.domain.steam import compat_mapping_key, steam_quote_path
from doomdeck.infrastructure.processes import is_process_running

ProcessDetector = Callable[[list[str]], bool]
SteamShutdown = Callable[[logging.Logger, bool], None]
DOOMRUNNER_SHORTCUT_NAME = "Doom Runner"
DOOMDECK_PRESET_SHORTCUT_PREFIX = "DoomDeck - "


@dataclasses.dataclass(frozen=True)
class SteamShortcutSettings:
    # A dry run does not ask Steam to shut down; file writes go through the Workspace.
    dry_run: bool
    allow_steam_running: bool = False
    shutdown_steam: bool = False
    proton_compat_tool: str = ""


def doomrunner_proton_options_path(steam: SteamInfo, appid: int) -> Path | None:
    if not steam.steam_root:
        return None
    return (
        steam.steam_root
        / "steamapps"
        / "compatdata"
        / compat_mapping_key(appid)
        / "pfx"
        / "drive_c"
        / "users"
        / "steamuser"
        / "AppData"
        / "Roaming"
        / "DoomRunner"
        / "options.json"
    )


def doomrunner_shortcut_proton_options_paths(
    steam: SteamInfo,
    dirs: Dirs,
    steam_library: SteamLibrary,
    logger: logging.Logger,
) -> list[Path]:
    """Return the Proton-prefix options.json paths of the Doom Runner shortcuts that run the managed install."""
    if not steam.shortcuts_vdf or not steam.shortcuts_vdf.exists():
        return []
    try:
        shortcuts = steam_library.read_shortcuts(steam.shortcuts_vdf)
    except (DoomDeckError, OSError) as exc:
        logger.warning("Could not read Steam shortcuts to find Doom Runner's Proton prefix: %s", exc)
        return []
    doomrunner_exe = dirs.doomrunner / "DoomRunner.exe"
    target_exe = steam_quote_path(doomrunner_exe)
    paths: list[Path] = []
    for shortcut in shortcuts:
        if shortcut.appname != DOOMRUNNER_SHORTCUT_NAME or shortcut.appid is None or shortcut.exe != target_exe:
            continue
        proton_options = doomrunner_proton_options_path(steam, shortcut.appid)
        if proton_options is not None:
            paths.append(proton_options)
    if not paths:
        logger.info(
            "No Doom Runner Steam shortcut runs %s in %s; skipping its Proton-prefix options",
            doomrunner_exe,
            steam.shortcuts_vdf,
        )
    return paths


def shutdown_steam(logger: logging.Logger, dry_run: bool) -> None:
    logger.info("Request Steam shutdown")
    if dry_run:
        return
    candidates = [["steam", "-shutdown"], ["steam-runtime", "-shutdown"]]
    for cmd in candidates:
        if shutil.which(cmd[0]):
            subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(8)
            return
    logger.warning("Steam command not found; close Steam manually before modifying Steam shortcut and compatibility files")


def add_or_update_doomrunner_shortcut(
    shortcuts_path: Path,
    dirs: Dirs,
    settings: SteamShortcutSettings,
    workspace: Workspace,
    steam_library: SteamLibrary,
    logger: logging.Logger,
    *,
    process_detector: ProcessDetector = is_process_running,
    steam_shutdown: SteamShutdown = shutdown_steam,
) -> int:
    return add_or_update_steam_shortcut(
        shortcuts_path,
        DOOMRUNNER_SHORTCUT_NAME,
        dirs.doomrunner / "DoomRunner.exe",
        dirs.doomrunner,
        settings,
        workspace,
        steam_library,
        logger,
        process_detector=process_detector,
        steam_shutdown=steam_shutdown,
        remove_extra_doomdeck_shortcuts=True,
    )


def add_or_update_steam_shortcut(
    shortcuts_path: Path,
    appname: str,
    exe: Path,
    start_dir: Path,
    settings: SteamShortcutSettings,
    workspace: Workspace,
    steam_library: SteamLibrary,
    logger: logging.Logger,
    launch_options: str = "",
    match_exe: bool = True,
    *,
    remove_extra_doomdeck_shortcuts: bool = False,
    process_detector: ProcessDetector = is_process_running,
    steam_shutdown: SteamShutdown = shutdown_steam,
) -> int:
    if process_detector(["steamwebhelper", "steam -", "/steam"]):
        if settings.shutdown_steam:
            steam_shutdown(logger, settings.dry_run)
        elif not settings.allow_steam_running:
            raise DoomDeckError(
                "Steam appears to be running. Close Steam first, rerun with --shutdown-steam, "
                "or use --skip-steam-shortcut."
            )
        else:
            logger.warning("Steam appears to be running; modifying Steam shortcut and compatibility files anyway because --allow-steam-running was set")

    update = steam_library.upsert_shortcut(
        shortcuts_path,
        appname,
        exe,
        start_dir,
        tags=["Doom", "Tools"],
        launch_options=launch_options,
        match_exe=match_exe,
        remove_other=is_doomdeck_managed_shortcut if remove_extra_doomdeck_shortcuts else None,
    )
    if update.created:
        logger.info("Add Steam shortcut %s at index %s in %s", appname, update.key, shortcuts_path)
    else:
        logger.info("Update existing Steam shortcut %s in %s", appname, shortcuts_path)
    if update.removed:
        logger.info("Remove extra DoomDeck-managed Steam shortcuts: %s", ", ".join(update.removed))
    workspace.backup(shortcuts_path, label="shortcuts.vdf", replacement=update.content)
    workspace.write_bytes(shortcuts_path, update.content)
    if settings.proton_compat_tool:
        add_or_update_steam_compat_mapping(
            shortcuts_path.parent / "localconfig.vdf",
            update.appid,
            settings.proton_compat_tool,
            workspace,
            steam_library,
            logger,
        )
    return update.appid


def is_doomdeck_managed_shortcut(appname: str) -> bool:
    return appname == DOOMRUNNER_SHORTCUT_NAME or appname.startswith(DOOMDECK_PRESET_SHORTCUT_PREFIX)


def add_or_update_steam_compat_mapping(
    localconfig_path: Path,
    appid: int,
    compat_tool: str,
    workspace: Workspace,
    steam_library: SteamLibrary,
    logger: logging.Logger,
) -> None:
    content = steam_library.set_compat_tool(localconfig_path, appid, compat_tool)
    workspace.backup(localconfig_path, label="localconfig.vdf", replacement=content)
    logger.info("Set Steam compatibility tool for appid %s to %s in %s", appid, compat_tool, localconfig_path)
    workspace.write_text(localconfig_path, content)
