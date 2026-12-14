"""Install workflow planning and orchestration."""
from __future__ import annotations

import dataclasses
import json
import logging
from pathlib import Path

from doomdeck.application.docs import write_docs
from doomdeck.application.doomrunner import (
    DoomRunnerLiveConfigSettings,
    doomrunner_options_paths,
    write_doomrunner_live_config,
)
from doomdeck.application.graphics import (
    GraphicsRequest,
    GraphicsState,
    graphics_apply_fields,
    graphics_plan,
    graphics_state_json,
)
from doomdeck.application.launchers import (
    read_existing_preset_manifest,
    refresh_existing_doomrunner_content_groups,
    write_content_group_metadata,
    write_launchers_and_manifest,
    write_preset_manifest,
)
from doomdeck.application.mod_resolution import (
    PROJECT_BRUTALITY_REPO,
    ModRequest,
    resolve_managed_mod,
)
from doomdeck.application.moddb_wads import install_moddb_wad_urls
from doomdeck.application.ports import Clock
from doomdeck.application.steam import (
    SteamShortcutSettings,
    add_or_update_doomrunner_shortcut,
    doomrunner_proton_options_path,
)
from doomdeck.application.steam_discovery import DOOM_PLUS_DOOM_II_APP_ID
from doomdeck.application.steam_input import (
    deploy_steam_input_profile,
    write_managed_steam_input_profile,
)
from doomdeck.application.uzdoom import write_uzdoom_configs
from doomdeck.application.validation import SteamOSDetector, validate_installation
from doomdeck.application.wads import import_game_sources
from doomdeck.application.windows_apps import install_windows_app_from_github
from doomdeck.domain.device import DeviceProfile
from doomdeck.domain.models import Dirs, DoomDeckError, SteamInfo, ValidationItem
from doomdeck.domain.mods import BRUTAL_DOOM_MOD, PROJECT_BRUTALITY_MOD
from doomdeck.domain.paths import all_managed_dirs
from doomdeck.infrastructure.files import atomic_write_text, ensure_dir
from doomdeck.infrastructure.moddb import BRUTAL_DOOM_MODDB_URL


@dataclasses.dataclass(frozen=True)
class InstallRequest:
    """User choices for one `install` run."""

    dry_run: bool
    skip_downloads: bool
    force_download: bool
    doomrunner_asset_url: str | None
    uzdoom_asset_url: str | None
    game_dirs: tuple[Path, ...]
    graphics: GraphicsRequest
    brutal_doom: ModRequest
    project_brutality: ModRequest
    skip_steam_shortcut: bool
    skip_doomrunner_live_config: bool
    allow_steam_running: bool
    shutdown_steam: bool
    proton_compat_tool: str
    experimental_doomrunner_config: bool


@dataclasses.dataclass(frozen=True)
class InstallEnvironment:
    """Detected machine state an install run works against."""

    dirs: Dirs
    steam: SteamInfo
    device: DeviceProfile
    graphics: GraphicsState
    apply_graphics: bool
    steamos_ok: bool
    steamos_msg: str


@dataclasses.dataclass(frozen=True)
class InstallAction:
    id: str
    description: str


@dataclasses.dataclass(frozen=True)
class InstallPlan:
    actions: tuple[InstallAction, ...]

    def render_actions(self) -> list[str]:
        return [action.description for action in self.actions]


def build_install_plan(
    *,
    dirs: Dirs,
    steam: SteamInfo,
    appid: str,
    steamos_msg: str,
    skip_steam_shortcut: bool,
    deck: bool = True,
    device_msg: str | None = None,
) -> InstallPlan:
    actions = [
        InstallAction("managed-layout", f"Create/update managed layout under {dirs.root}"),
        InstallAction("steamos-check", f"Linux environment check: {steamos_msg}"),
        InstallAction("steam-root-detection", f"Detect Steam root: {steam.steam_root if steam.steam_root else 'not found'}"),
        InstallAction(
            "steam-app-detection",
            f"Detect Steam DOOM + DOOM II app {appid}: {steam.app_install_dir if steam.app_install_dir else 'not found'}",
        ),
        InstallAction("doomrunner-windows", "Install or reuse Windows Doom Runner for Proton"),
        InstallAction("uzdoom-windows", "Install or reuse Windows UZDoom for Proton"),
        InstallAction("steam-wads", "Copy user-owned game IWADs from Steam and supplied game directories into the managed tree"),
        InstallAction("uzdoom-launchers", "Create UZDoom classic/modern/modded config templates and Steam launch metadata"),
        InstallAction("steam-input-profile", "Generate a Steam Deck Steam Input profile" if deck else "Leave Steam Input controller layout unchanged"),
        InstallAction("brutal-doom", "Check/update Brutal Doom from ModDB or install a supplied .pk3/.zip"),
        InstallAction("project-brutality", "Check/update Project Brutality from GitHub and add a Doom Runner preset"),
        InstallAction("doomrunner-config", "Generate Doom Runner options.json copies, setup guide, and stable preset manifest"),
    ]
    if device_msg:
        actions.insert(2, InstallAction("device-detection", device_msg))
    if not skip_steam_shortcut:
        actions.append(
            InstallAction(
                "steam-shortcut",
                f"Add/update the single Steam non-Steam shortcut for Windows Doom Runner at {_shortcuts_label(steam.shortcuts_vdf)}",
            )
        )
    return InstallPlan(tuple(actions))


def build_install_actions(
    *,
    dirs: Dirs,
    steam: SteamInfo,
    appid: str,
    steamos_msg: str,
    skip_steam_shortcut: bool,
) -> list[str]:
    return build_install_plan(
        dirs=dirs,
        steam=steam,
        appid=appid,
        steamos_msg=steamos_msg,
        skip_steam_shortcut=skip_steam_shortcut,
    ).render_actions()


def _shortcuts_label(shortcuts_vdf: Path | None) -> str:
    return str(shortcuts_vdf) if shortcuts_vdf else "unknown shortcuts.vdf"


def planned_install_actions(request: InstallRequest, environment: InstallEnvironment) -> list[str]:
    device = environment.device
    plan = build_install_plan(
        dirs=environment.dirs,
        steam=environment.steam,
        appid=DOOM_PLUS_DOOM_II_APP_ID,
        steamos_msg=environment.steamos_msg,
        skip_steam_shortcut=request.skip_steam_shortcut,
        deck=device.deck,
        device_msg=f"Device profile: {device.mode} ({device.evidence})",
    )
    return [*plan.render_actions(), *graphics_plan(environment.graphics, environment.apply_graphics)]


def run_install(
    request: InstallRequest,
    environment: InstallEnvironment,
    logger: logging.Logger,
    *,
    user_agent: str,
    steamos_detector: SteamOSDetector,
    clock: Clock,
) -> list[ValidationItem]:
    dirs = environment.dirs
    steam = environment.steam
    device = environment.device
    graphics = environment.graphics
    dry_run = request.dry_run

    if not environment.steamos_ok and not environment.steamos_msg.startswith("Linux detected,"):
        logger.warning("Environment warning: %s", environment.steamos_msg)
    for directory in all_managed_dirs(dirs):
        ensure_dir(directory, dry_run, logger)

    for repo, target_dir, expected_exe, explicit_url in (
        ("Youda008/DoomRunner", dirs.doomrunner, "DoomRunner.exe", request.doomrunner_asset_url),
        ("UZDoom/UZDoom", dirs.uzdoom, "uzdoom.exe", request.uzdoom_asset_url),
    ):
        install_windows_app_from_github(
            repo,
            target_dir,
            expected_exe,
            explicit_url=explicit_url,
            downloads_dir=dirs.downloads,
            backups_dir=dirs.backups,
            skip_downloads=request.skip_downloads,
            force_download=request.force_download,
            dry_run=dry_run,
            user_agent=user_agent,
            logger=logger,
            clock=clock,
        )
    atomic_write_text(
        dirs.configs / "device.json",
        json.dumps({"mode": device.mode, "evidence": device.evidence}, indent=2) + "\n",
        dry_run,
        logger,
    )
    atomic_write_text(dirs.configs / "graphics.json", graphics_state_json(graphics), dry_run, logger)
    engine_fields, launcher_fields = graphics_apply_fields(request.graphics, graphics.settings)
    write_uzdoom_configs(
        dirs, dry_run, logger, deck=device.deck, graphics=graphics.settings,
        apply_graphics=environment.apply_graphics, graphics_fields=engine_fields,
    )
    if device.deck:
        write_managed_steam_input_profile(dirs, dry_run, logger)

    import_game_sources(steam, list(request.game_dirs), dirs, dry_run, logger)

    brutal_path = resolve_managed_mod(BRUTAL_DOOM_MOD, request.brutal_doom, dirs, logger, user_agent=user_agent)
    if brutal_path:
        logger.info("Brutal Doom alias: %s", brutal_path)
    else:
        logger.warning("Brutal Doom is not installed. Rerun without --skip-downloads/--skip-brutal-doom or use --brutal-doom-file.")

    project_brutality_path = resolve_managed_mod(
        PROJECT_BRUTALITY_MOD, request.project_brutality, dirs, logger, user_agent=user_agent
    )
    if project_brutality_path:
        logger.info("Project Brutality alias: %s", project_brutality_path)
    else:
        logger.warning("Project Brutality is not installed. Rerun without --skip-downloads/--skip-project-brutality or use --project-brutality-file.")

    manifest = write_launchers_and_manifest(dirs, brutal_path, project_brutality_path, dry_run, logger, clock=clock)
    write_docs(
        dirs,
        manifest,
        brutal_path,
        project_brutality_path,
        dry_run,
        logger,
        appid=DOOM_PLUS_DOOM_II_APP_ID,
        brutal_doom_source_url=BRUTAL_DOOM_MODDB_URL,
        project_brutality_repo=PROJECT_BRUTALITY_REPO,
        deck=device.deck,
        graphics=graphics.settings,
    )
    _write_doomrunner_options_policy_note(dirs, request.experimental_doomrunner_config, dry_run, logger)

    extra_doomrunner_options_paths: list[Path] = []
    if not request.skip_steam_shortcut:
        if not steam.shortcuts_vdf:
            raise DoomDeckError("Could not locate Steam userdata/config/shortcuts.vdf path. Use --steam-root and/or --steam-user-id.")
        shortcut_settings = SteamShortcutSettings(
            dry_run=dry_run,
            allow_steam_running=request.allow_steam_running,
            shutdown_steam=request.shutdown_steam,
            proton_compat_tool=request.proton_compat_tool,
        )
        doomrunner_appid = add_or_update_doomrunner_shortcut(
            steam.shortcuts_vdf,
            dirs,
            shortcut_settings,
            logger,
        )
        proton_options = doomrunner_proton_options_path(steam, doomrunner_appid)
        if proton_options:
            extra_doomrunner_options_paths.append(proton_options)
        if device.deck:
            deploy_steam_input_profile(dirs, steam, doomrunner_appid, dry_run, logger)
        logger.info("Restart Steam before expecting the non-Steam shortcut to appear in Gaming Mode")

    write_doomrunner_live_config(
        dirs,
        manifest,
        DoomRunnerLiveConfigSettings(
            dry_run=dry_run,
            skip=request.skip_doomrunner_live_config,
            extra_options_paths=tuple(extra_doomrunner_options_paths),
            deck=device.deck,
            graphics=graphics.settings,
            apply_graphics=environment.apply_graphics,
            graphics_fields=launcher_fields,
        ),
        logger,
    )

    return validate_installation(dirs, steam, logger, dry_run=dry_run, device=device, steamos_detector=steamos_detector)


def run_install_wads(
    dirs: Dirs,
    page_urls: list[str],
    logger: logging.Logger,
    *,
    dry_run: bool,
    force_download: bool,
    user_agent: str,
) -> None:
    for directory in [dirs.root, dirs.configs, dirs.doomrunner_config, dirs.downloads, dirs.pwads, dirs.backups, dirs.logs]:
        ensure_dir(directory, dry_run, logger)

    moddb_wads = install_moddb_wad_urls(
        page_urls,
        dirs.downloads,
        dirs.pwads,
        dirs.backups,
        dry_run,
        logger,
        force_download=force_download,
        user_agent=user_agent,
    )
    if moddb_wads:
        logger.info("Installed ModDB WAD payloads: %s", ", ".join(str(path) for path in moddb_wads))
    else:
        logger.info("No ModDB WAD payloads installed")
    manifest = read_existing_preset_manifest(dirs)
    content_groups = write_content_group_metadata(dirs, manifest, dry_run, logger)
    if manifest is not None:
        write_preset_manifest(dirs, manifest.with_content_groups(content_groups), dry_run, logger)
    refresh_existing_doomrunner_content_groups(dirs, content_groups, dry_run, logger)


def _write_doomrunner_options_policy_note(
    dirs: Dirs,
    experimental_requested: bool,
    dry_run: bool,
    logger: logging.Logger,
) -> None:
    note: dict[str, object] = {
        "note": "Generated Doom Runner options.json copies are enabled by default.",
        "managed_options_json": str(doomrunner_options_paths(dirs)[0]),
        "managed_compatibility_options_json": str(doomrunner_options_paths(dirs)[1]),
        "backup_directory": str(dirs.backups),
        "generated_from": [
            str(dirs.doomrunner_config / "preset-manifest.json"),
            str(dirs.docs / "DOOM_RUNNER_SETUP.md"),
        ],
    }
    if experimental_requested:
        note["experimental_requested"] = True
        note["result"] = "This flag is kept for compatibility; generated options.json copies are now written by default."
    atomic_write_text(dirs.doomrunner_config / "options-json-policy.json", json.dumps(note, indent=2) + "\n", dry_run, logger)
