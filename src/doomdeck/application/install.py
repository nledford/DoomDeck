"""Install workflow planning and orchestration."""
from __future__ import annotations

import dataclasses
import json
import logging
from pathlib import Path

from doomdeck.application.docs import write_docs, write_doomrunner_setup_guide
from doomdeck.application.doomrunner import (
    DoomRunnerLiveConfigSettings,
    ProcessDetector,
    doomrunner_options_paths,
    ensure_doomrunner_not_running,
    write_doomrunner_live_config,
)
from doomdeck.application.graphics import (
    GraphicsRequest,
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
    UpstreamSources,
    resolve_managed_mod,
)
from doomdeck.application.moddb_wads import install_moddb_wad_urls
from doomdeck.application.ports import Clock, SteamLibrary, Workspace
from doomdeck.application.steam import (
    SteamShortcutSettings,
    add_or_update_doomrunner_shortcut,
    doomrunner_proton_options_path,
    doomrunner_shortcut_proton_options_paths,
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
from doomdeck.domain.doomrunner import DOOMRUNNER_OPTIONS_FILE
from doomdeck.domain.graphics import GraphicsState
from doomdeck.domain.models import Dirs, DoomDeckError, SteamInfo, ValidationItem
from doomdeck.domain.mods import (
    BRUTAL_DOOM_MOD,
    BRUTAL_DOOM_MODDB_URL,
    PROJECT_BRUTALITY_MOD,
)
from doomdeck.domain.paths import all_managed_dirs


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
    sources: UpstreamSources,
    steamos_detector: SteamOSDetector,
    workspace: Workspace,
    clock: Clock,
    steam_library: SteamLibrary,
    process_detector: ProcessDetector,
) -> list[ValidationItem]:
    dirs = environment.dirs
    steam = environment.steam
    device = environment.device
    graphics = environment.graphics
    dry_run = request.dry_run

    if _changes_doomrunner(request):
        ensure_doomrunner_not_running(process_detector, before="installing")
    if not environment.steamos_ok and not environment.steamos_msg.startswith("Linux detected,"):
        logger.warning("Environment warning: %s", environment.steamos_msg)
    for directory in all_managed_dirs(dirs):
        workspace.ensure_dir(directory)

    for repo, target_dir, expected_exe, explicit_url, user_files in (
        ("Youda008/DoomRunner", dirs.doomrunner, "DoomRunner.exe", request.doomrunner_asset_url, (DOOMRUNNER_OPTIONS_FILE,)),
        ("UZDoom/UZDoom", dirs.uzdoom, "uzdoom.exe", request.uzdoom_asset_url, ()),
    ):
        install_windows_app_from_github(
            repo,
            target_dir,
            expected_exe,
            explicit_url=explicit_url,
            downloads_dir=dirs.downloads,
            skip_downloads=request.skip_downloads,
            force_download=request.force_download,
            releases=sources.releases,
            downloader=sources.downloader,
            workspace=workspace,
            logger=logger,
            clock=clock,
            user_files=user_files,
        )
    workspace.write_text(dirs.configs / "device.json", json.dumps({"mode": device.mode, "evidence": device.evidence}, indent=2) + "\n")
    workspace.write_text(dirs.configs / "graphics.json", graphics_state_json(graphics))
    engine_fields, launcher_fields = graphics_apply_fields(request.graphics, graphics.settings)
    write_uzdoom_configs(
        dirs, workspace, logger, deck=device.deck, graphics=graphics.settings,
        apply_graphics=environment.apply_graphics, graphics_fields=engine_fields,
    )
    if device.deck:
        write_managed_steam_input_profile(dirs, workspace, steam_library)

    import_game_sources(steam, list(request.game_dirs), dirs, workspace, logger)

    brutal_path = resolve_managed_mod(BRUTAL_DOOM_MOD, request.brutal_doom, dirs, workspace, logger, clock=clock, sources=sources)
    if brutal_path:
        logger.info("Brutal Doom alias: %s", brutal_path)
    else:
        logger.warning("Brutal Doom is not installed. Rerun without --skip-downloads/--skip-brutal-doom or use --brutal-doom-file.")

    project_brutality_path = resolve_managed_mod(
        PROJECT_BRUTALITY_MOD, request.project_brutality, dirs, workspace, logger, clock=clock, sources=sources
    )
    if project_brutality_path:
        logger.info("Project Brutality alias: %s", project_brutality_path)
    else:
        logger.warning("Project Brutality is not installed. Rerun without --skip-downloads/--skip-project-brutality or use --project-brutality-file.")

    manifest = write_launchers_and_manifest(dirs, brutal_path, project_brutality_path, workspace, logger, clock=clock)
    write_docs(
        dirs,
        manifest,
        brutal_path,
        project_brutality_path,
        workspace,
        logger,
        appid=DOOM_PLUS_DOOM_II_APP_ID,
        brutal_doom_source_url=BRUTAL_DOOM_MODDB_URL,
        project_brutality_repo=PROJECT_BRUTALITY_REPO,
        deck=device.deck,
        graphics=graphics.settings,
    )
    _write_doomrunner_options_policy_note(dirs, request.experimental_doomrunner_config, workspace, logger)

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
            workspace,
            steam_library,
            logger,
            process_detector=process_detector,
        )
        proton_options = doomrunner_proton_options_path(steam, doomrunner_appid)
        if proton_options:
            extra_doomrunner_options_paths.append(proton_options)
        if device.deck:
            deploy_steam_input_profile(steam, doomrunner_appid, workspace, steam_library, logger)
        logger.info("Restart Steam before expecting the non-Steam shortcut to appear in Gaming Mode")

    write_doomrunner_live_config(
        dirs,
        manifest,
        DoomRunnerLiveConfigSettings(
            skip=request.skip_doomrunner_live_config,
            extra_options_paths=tuple(extra_doomrunner_options_paths),
            deck=device.deck,
            graphics=graphics.settings,
            apply_graphics=environment.apply_graphics,
            graphics_fields=launcher_fields,
        ),
        workspace,
        logger,
        process_detector=process_detector,
    )

    return validate_installation(
        dirs,
        steam,
        logger,
        dry_run=dry_run,
        steam_library=steam_library,
        device=device,
        steamos_detector=steamos_detector,
    )


def run_install_wads(
    dirs: Dirs,
    page_urls: list[str],
    workspace: Workspace,
    logger: logging.Logger,
    *,
    sources: UpstreamSources,
    steam: SteamInfo,
    steam_library: SteamLibrary,
    dry_run: bool,
    force_download: bool,
    process_detector: ProcessDetector,
) -> None:
    # The Proton-prefix copy is the live file Doom Runner rewrites on exit, so check before changing anything.
    proton_options = [
        path for path in doomrunner_shortcut_proton_options_paths(steam, dirs, steam_library, logger) if path.exists()
    ]
    if proton_options:
        ensure_doomrunner_not_running(process_detector)
    for directory in [dirs.root, dirs.configs, dirs.doomrunner_config, dirs.downloads, dirs.pwads, dirs.backups, dirs.logs]:
        workspace.ensure_dir(directory)

    moddb_wads = install_moddb_wad_urls(
        page_urls,
        dirs.downloads,
        dirs.pwads,
        workspace,
        logger,
        moddb=sources.moddb,
        downloader=sources.downloader,
        dry_run=dry_run,
        force_download=force_download,
    )
    if moddb_wads:
        logger.info("Installed ModDB WAD payloads: %s", ", ".join(str(path) for path in moddb_wads))
    else:
        logger.info("No ModDB WAD payloads installed")
    manifest = read_existing_preset_manifest(dirs)
    content_groups = write_content_group_metadata(dirs, manifest, workspace, logger)
    if manifest is not None:
        manifest = manifest.with_content_groups(content_groups)
        write_preset_manifest(dirs, manifest, workspace, logger)
        write_doomrunner_setup_guide(dirs, manifest, workspace)
    refresh_existing_doomrunner_content_groups(
        dirs,
        content_groups,
        workspace,
        logger,
        extra_options_paths=proton_options,
    )


def _changes_doomrunner(request: InstallRequest) -> bool:
    """Whether this install may replace Doom Runner's folder or rewrite its options.json copies.

    A dry run never replaces the folder; the live config step refuses dry runs on its own terms.
    """
    replaces_doomrunner = not request.dry_run and (not request.skip_downloads or bool(request.doomrunner_asset_url))
    return replaces_doomrunner or not request.skip_doomrunner_live_config


def _write_doomrunner_options_policy_note(
    dirs: Dirs,
    experimental_requested: bool,
    workspace: Workspace,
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
    workspace.write_text(dirs.doomrunner_config / "options-json-policy.json", json.dumps(note, indent=2) + "\n")
