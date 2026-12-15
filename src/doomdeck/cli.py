#!/usr/bin/env python3
"""
DoomDeck CLI

Steam Deck Doom modding setup automation for:
- Discovery and copying of user-owned game data from Steam and local directories
- Windows Doom Runner installation for Proton
- Windows UZDoom installation for Proton
- Brutal Doom manual-drop validation
- Steam non-Steam shortcut integration for Doom Runner
- UZDoom launch metadata for vanilla-style, UZDoom, Brutal Doom, and Project Brutality presets
- Doom Runner options.json generation with Proton-visible Windows paths

Design goals:
- User-space only by default
- Safe, idempotent, rerunnable
- No root requirement
- Back up Steam shortcuts.vdf before modification
- Back up Doom Runner options.json before modification

Tested for syntax on Python 3.11. Should work on Python 3.10+.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from collections.abc import Iterable
from pathlib import Path

from doomdeck import __version__
from doomdeck.application.graphics import GraphicsRequest, resolve_graphics
from doomdeck.application.install import (
    InstallEnvironment,
    InstallRequest,
    planned_install_actions,
    run_install,
    run_install_wads,
)
from doomdeck.application.maintenance import (
    create_backup,
    execute_clean,
    execute_restore,
    plan_backup,
    plan_clean,
    plan_restore,
)
from doomdeck.application.mod_resolution import ModRequest, UpstreamSources
from doomdeck.application.self_update import (
    DEFAULT_SELF_UPDATE_REF,
    DEFAULT_SELF_UPDATE_REPO_URL,
    SelfUpdateRequest,
    apply_self_update,
    resolve_self_update_plan,
)
from doomdeck.application.steam_discovery import (
    SteamDiscoverySettings,
    detect_steamos,
    discover_steam,
    discover_steam_user,
)
from doomdeck.application.validation import (
    VALIDATION_REPORT_TITLE,
    format_validation_report,
    validate_installation,
    validation_has_failures,
)
from doomdeck.domain.models import Dirs, DoomDeckError, ValidationItem
from doomdeck.domain.paths import build_dirs, expand_path
from doomdeck.domain.timestamps import unique_stamp
from doomdeck.infrastructure.clock import SystemClock
from doomdeck.infrastructure.device import detect_device
from doomdeck.infrastructure.downloads import HttpDownloader
from doomdeck.infrastructure.files import DryRunWorkspace, FileWorkspace
from doomdeck.infrastructure.github_releases import GitHubReleaseSource
from doomdeck.infrastructure.moddb import ModDBPageSource
from doomdeck.infrastructure.processes import is_process_running
from doomdeck.infrastructure.steam_library import VdfSteamLibrary
from doomdeck.infrastructure.terminal import (
    ConsoleLogHandler,
    TerminalDownloadProgress,
    render_plan,
    render_validation_report,
    terminal_console,
)

DEFAULT_ROOT = Path.home() / "Games" / "Doom"
SCRIPT_VERSION = "2026.05.31"

GITHUB_USER_AGENT = f"doomdeck/{SCRIPT_VERSION}"


def configure_logging(dirs: Dirs, verbose: bool, dry_run: bool, *, creates_root: bool) -> logging.Logger:
    """Log to the console and to a file under the managed root.

    A command that does not create the managed root (`creates_root=False`) logs to the console only
    while the root is missing, so that logging does not create the folder the command checks for.
    """
    logger = configure_console_logging(verbose)
    if dry_run:
        logger.info("Dry run: no log file will be written")
        return logger
    if not creates_root and not dirs.root.exists():
        logger.info("No log file will be written; managed root does not exist: %s", dirs.root)
        return logger
    dirs.logs.mkdir(parents=True, exist_ok=True)
    logfile = dirs.logs / f"doom-deck-setup-{unique_stamp(SystemClock().now())}.log"
    file_handler = logging.FileHandler(logfile, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(file_handler)
    logger.info("Logging to %s", logfile)
    return logger


def configure_console_logging(verbose: bool) -> logging.Logger:
    """Log `LEVEL: message` lines to stderr, with the level styled when stderr is an interactive terminal."""
    logger = logging.getLogger("doom_deck_setup")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    terminal = terminal_console(sys.stderr)
    if terminal is None:
        console: logging.Handler = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    else:
        console = ConsoleLogHandler(terminal)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.addHandler(console)
    return logger


def build_downloader(logger: logging.Logger, *, dry_run: bool = False) -> HttpDownloader:
    """Build the downloader, with a progress bar on stderr when it is an interactive terminal."""
    terminal = terminal_console(sys.stderr)
    progress = TerminalDownloadProgress(terminal) if terminal is not None else None
    return HttpDownloader(logger, GITHUB_USER_AGENT, dry_run=dry_run, progress=progress)


def build_workspace(dirs: Dirs, logger: logging.Logger, dry_run: bool, clock: SystemClock) -> FileWorkspace:
    workspace_type = DryRunWorkspace if dry_run else FileWorkspace
    return workspace_type(dirs.backups, logger, clock.now)


def build_upstream_sources(logger: logging.Logger, dry_run: bool) -> UpstreamSources:
    return UpstreamSources(
        downloader=build_downloader(logger, dry_run=dry_run),
        releases=GitHubReleaseSource(logger, GITHUB_USER_AGENT),
        moddb=ModDBPageSource(logger, GITHUB_USER_AGENT),
    )


def print_plan(title: str, actions: Iterable[str]) -> None:
    terminal = terminal_console(sys.stdout)
    if terminal is not None:
        render_plan(terminal, title, actions)
        return
    print(f"\n{title}")
    print("=" * len(title))
    for action in actions:
        print(f"- {action}")
    print()


def print_validation_report(items: Iterable[ValidationItem]) -> None:
    terminal = terminal_console(sys.stdout)
    if terminal is not None:
        render_validation_report(terminal, VALIDATION_REPORT_TITLE, items)
        return
    sys.stdout.write(format_validation_report(items))


def parse_resolution(value: str) -> str:
    normalized = value.lower()
    if normalized == "native":
        return normalized
    match = re.fullmatch(r"([1-9][0-9]*)x([1-9][0-9]*)", normalized)
    if not match:
        raise argparse.ArgumentTypeError("resolution must be WIDTHxHEIGHT or native")
    return normalized


def parse_fps(value: str) -> str:
    normalized = value.lower()
    if normalized == "uncapped":
        return normalized
    if not re.fullmatch(r"[1-9][0-9]*", normalized):
        raise argparse.ArgumentTypeError("FPS must be a positive integer or uncapped")
    return normalized


def parse_monitor_index(value: str) -> int:
    if not re.fullmatch(r"[0-9]+", value):
        raise argparse.ArgumentTypeError("monitor index must be a nonnegative integer")
    return int(value)


def _optional_path(value: str | None) -> Path | None:
    return expand_path(value) if value else None


def graphics_request_from_args(args: argparse.Namespace) -> GraphicsRequest:
    return GraphicsRequest(
        preset=args.graphics_preset,
        resolution=args.resolution,
        fps=args.fps,
        monitor_index=args.monitor_index,
        redetect=args.redetect_graphics,
        reapply=args.reapply_graphics,
    )


def install_request_from_args(args: argparse.Namespace) -> InstallRequest:
    return InstallRequest(
        dry_run=args.dry_run,
        skip_downloads=args.skip_downloads,
        force_download=args.force_download,
        doomrunner_asset_url=args.doomrunner_asset_url,
        uzdoom_asset_url=args.uzdoom_asset_url,
        game_dirs=tuple(expand_path(path) for path in args.game_dir),
        graphics=graphics_request_from_args(args),
        brutal_doom=ModRequest(
            file=_optional_path(args.brutal_doom_file),
            url=args.brutal_doom_url,
            skip=args.skip_brutal_doom,
            skip_downloads=args.skip_downloads,
            force_download=args.force_download,
            dry_run=args.dry_run,
            channel=args.brutal_doom_channel,
        ),
        project_brutality=ModRequest(
            file=_optional_path(args.project_brutality_file),
            url=args.project_brutality_url,
            skip=args.skip_project_brutality,
            skip_downloads=args.skip_downloads,
            force_download=args.force_download,
            dry_run=args.dry_run,
        ),
        skip_steam_shortcut=args.skip_steam_shortcut,
        skip_doomrunner_live_config=args.skip_doomrunner_live_config,
        allow_steam_running=args.allow_steam_running,
        shutdown_steam=args.shutdown_steam,
        proton_compat_tool=args.proton_compat_tool,
        experimental_doomrunner_config=args.experimental_doomrunner_config,
    )


def install(args: argparse.Namespace) -> int:
    request = install_request_from_args(args)
    dirs = build_dirs(expand_path(args.root))
    logger = configure_logging(dirs, args.verbose, args.dry_run, creates_root=True)
    device = detect_device(args.device)
    graphics, apply_graphics = resolve_graphics(request.graphics, dirs.configs, device)
    steamos_ok, steamos_msg = detect_steamos()
    steam = discover_steam(SteamDiscoverySettings(args.steam_root, args.steam_user_id), logger)
    environment = InstallEnvironment(dirs, steam, device, graphics, apply_graphics, steamos_ok, steamos_msg)
    print_plan("Planned install actions", planned_install_actions(request, environment))

    clock = SystemClock()
    report = run_install(
        request,
        environment,
        logger,
        sources=build_upstream_sources(logger, args.dry_run),
        steamos_detector=detect_steamos,
        workspace=build_workspace(dirs, logger, args.dry_run, clock),
        clock=clock,
        steam_library=VdfSteamLibrary(),
        process_detector=is_process_running,
    )
    print_validation_report(report)
    return 1 if validation_has_failures(report) else 0


def install_wads(args: argparse.Namespace) -> int:
    dirs = build_dirs(expand_path(args.root))
    logger = configure_logging(dirs, args.verbose, args.dry_run, creates_root=True)
    print_plan(
        "Planned WAD install actions",
        [
            f"Create/update WAD directories under {dirs.root}",
            "Download requested ModDB WAD archives into the PWAD map directory",
            "Refresh Doom Runner content groups, including the Doom Runner shortcut's Proton-prefix options, and the setup guide",
        ],
    )
    run_install_wads(
        dirs,
        args.moddb_wad_urls,
        build_workspace(dirs, logger, args.dry_run, SystemClock()),
        logger,
        sources=build_upstream_sources(logger, args.dry_run),
        steam=discover_steam_user(SteamDiscoverySettings(args.steam_root, args.steam_user_id), logger),
        steam_library=VdfSteamLibrary(),
        dry_run=args.dry_run,
        force_download=args.force_download,
        process_detector=is_process_running,
    )
    return 0


def validate(args: argparse.Namespace) -> int:
    dirs = build_dirs(expand_path(args.root))
    logger = configure_logging(dirs, args.verbose, args.dry_run, creates_root=False)
    steam = discover_steam(SteamDiscoverySettings(args.steam_root, args.steam_user_id), logger)
    report = validate_installation(
        dirs,
        steam,
        logger,
        dry_run=args.dry_run,
        steam_library=VdfSteamLibrary(),
        steamos_detector=detect_steamos,
    )
    print_validation_report(report)
    return 1 if validation_has_failures(report) else 0


def create_backup_archive(args: argparse.Namespace) -> int:
    dirs = build_dirs(expand_path(args.root))
    logger = configure_logging(dirs, args.verbose, args.dry_run, creates_root=False)
    plan = plan_backup(dirs, SystemClock())
    print_plan("Planned backup actions", plan.render_actions())
    if args.dry_run:
        return 0
    create_backup(plan, logger)
    return 0


def clean(args: argparse.Namespace) -> int:
    dirs = build_dirs(expand_path(args.root))
    logger = configure_logging(dirs, args.verbose, args.dry_run, creates_root=False)
    plan = plan_clean(dirs, args.yes_delete, logger, SystemClock())
    if plan is None:
        return 0
    print_plan("Planned clean actions", plan.render_actions())
    if args.dry_run:
        return 0
    execute_clean(plan, logger)
    return 0


def restore(args: argparse.Namespace) -> int:
    dirs = build_dirs(expand_path(args.root))
    logger = configure_logging(dirs, args.verbose, args.dry_run, creates_root=False)
    plan = plan_restore(dirs, expand_path(args.backup_archive), SystemClock())
    print_plan("Planned restore actions", plan.render_actions())
    if args.dry_run:
        return 0
    execute_restore(plan, logger)
    return 0


def self_update(args: argparse.Namespace) -> int:
    logger = configure_console_logging(args.verbose)
    request = SelfUpdateRequest(
        repo_url=args.repo_url,
        ref=args.ref,
        archive_url=args.archive_url,
        install_dir=args.install_dir,
    )
    plan = resolve_self_update_plan(request, module_file=Path(__file__), releases=GitHubReleaseSource(logger, GITHUB_USER_AGENT))

    if args.check:
        print_plan(
            "DoomDeck self-update check",
            [
                f"Current version: {__version__}",
                f"Current source: {plan.install_dir}",
                f"Update archive: {plan.archive_url}",
                "Current source directory looks like a managed source-archive install",
            ],
        )
        return 0

    print_plan("Planned self-update actions", plan.render_actions())
    if args.dry_run:
        return 0

    apply_self_update(
        plan,
        logger,
        explicit_archive_url=args.archive_url,
        downloader=build_downloader(logger),
    )
    logger.info("Updated DoomDeck source install at %s", plan.install_dir)
    return 0


def add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help=f"Managed Doom root directory (default: {DEFAULT_ROOT})")
    parser.add_argument("--steam-root", help="Steam root override, e.g. ~/.local/share/Steam")
    parser.add_argument("--steam-user-id", help="Steam userdata numeric ID override")
    parser.add_argument("--dry-run", action="store_true", help="Print and log intended changes without writing files")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging to console")


def add_moddb_wad_url_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        dest="moddb_wad_urls",
        metavar="moddb_url",
        nargs="+",
        help="ModDB add-on/file page URL to download and extract .wad/.pk3 map payloads into pwads/",
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Set up Doom Runner, UZDoom, IWADs, launchers, and Steam integration on Steam Deck.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    install_parser = subparsers.add_parser("install", help="Install/update the managed Doom setup")
    add_common_args(install_parser)
    install_parser.add_argument("--game-dir", action="append", default=[], metavar="PATH", help="Additional directory containing user-owned game data (repeatable)")
    install_parser.add_argument("--device", choices=["auto", "deck", "handheld", "desktop"], default="auto", help="Device profile; auto detects known handhelds and uses neutral defaults otherwise")
    install_parser.add_argument("--graphics-preset", choices=["auto", "deck", "balanced", "high", "custom"], help="Choose and apply graphics defaults; auto uses the current hardware recommendation")
    install_parser.add_argument("--resolution", type=parse_resolution, metavar="WIDTHxHEIGHT|native", help="Set an explicit resolution or let the game choose its native/default resolution")
    install_parser.add_argument("--fps", type=parse_fps, metavar="FPS|uncapped", help="Set an FPS cap or remove the cap")
    install_parser.add_argument("--monitor-index", type=parse_monitor_index, metavar="N", help="Select a Doom Runner monitor dropdown index (0 = default); Linux display order may differ")
    install_parser.add_argument("--redetect-graphics", action="store_true", help="Refresh hardware observations and recommendation without changing selected graphics")
    install_parser.add_argument("--reapply-graphics", action="store_true", help="Reapply saved graphics defaults and overrides")
    install_parser.add_argument("--skip-downloads", action="store_true", help="Do not download Windows tools or managed mod archives; reuse files already in place")
    install_parser.add_argument("--force-download", action="store_true", help="Redownload release assets and managed mod archives even if present in downloads/")
    install_parser.add_argument("--doomrunner-asset-url", help="Explicit Doom Runner Windows ZIP URL override")
    install_parser.add_argument("--uzdoom-asset-url", help="Explicit UZDoom Windows ZIP URL override")
    install_parser.add_argument("--brutal-doom-url", help="Explicit Brutal Doom .pk3/.zip download URL override")
    install_parser.add_argument("--project-brutality-url", help="Explicit Project Brutality .pk3/.zip download URL override")
    install_parser.add_argument("--prefer-legacy-appimage", action="store_true", help="Deprecated compatibility flag; Windows ZIP assets are now used")
    install_parser.add_argument(
        "--proton-compat-tool",
        default="proton_10",
        help="Steam compatibility tool name to force for the generated Doom Runner shortcut",
    )
    install_parser.add_argument(
        "--brutal-doom-channel",
        choices=["latest", "stable"],
        default="latest",
        help="Brutal Doom ModDB channel: latest can include beta/test builds; stable prefers non-beta candidates",
    )
    install_parser.add_argument("--brutal-doom-file", help="Path to a manually downloaded Brutal Doom .pk3/.wad/.zip")
    install_parser.add_argument("--project-brutality-file", help="Path to a manually downloaded Project Brutality .pk3/.wad/.zip")
    install_parser.add_argument("--skip-brutal-doom", action="store_true", help="Do not download, update, or install Brutal Doom")
    install_parser.add_argument("--skip-project-brutality", action="store_true", help="Do not download or install Project Brutality")
    install_parser.add_argument("--skip-steam-shortcut", action="store_true", help="Do not modify Steam shortcuts.vdf or Proton compatibility mapping")
    install_parser.add_argument("--skip-doomrunner-live-config", action="store_true", help="Do not write Doom Runner generated options.json copies")
    install_parser.add_argument("--shutdown-steam", action="store_true", help="Attempt to shut down Steam before modifying shortcut and compatibility files")
    install_parser.add_argument("--allow-steam-running", action="store_true", help="Modify Steam shortcut and compatibility files even if Steam appears to be running")
    install_parser.add_argument(
        "--experimental-doomrunner-config",
        action="store_true",
        help="Deprecated compatibility flag; generated Doom Runner options.json copies are now written by default",
    )
    install_parser.set_defaults(func=install)

    install_wads_parser = subparsers.add_parser("install-wads", help="Install/update ModDB WAD archives only")
    add_common_args(install_wads_parser)
    install_wads_parser.add_argument("--force-download", action="store_true", help="Redownload WAD archives even if present in downloads/")
    add_moddb_wad_url_args(install_wads_parser)
    install_wads_parser.set_defaults(func=install_wads)

    validate_parser = subparsers.add_parser("validate", help="Validate the setup")
    add_common_args(validate_parser)
    validate_parser.set_defaults(func=validate)

    backup_parser = subparsers.add_parser("backup", help="Create a tar.gz backup of the managed Doom root")
    add_common_args(backup_parser)
    backup_parser.set_defaults(func=create_backup_archive)

    clean_parser = subparsers.add_parser("clean", help="Safely clean the managed Doom root")
    add_common_args(clean_parser)
    clean_parser.add_argument("--yes-delete", action="store_true", help="Actually delete the managed root after creating an external backup archive")
    clean_parser.set_defaults(func=clean)

    restore_parser = subparsers.add_parser("restore", help="Restore a backup archive")
    add_common_args(restore_parser)
    restore_parser.add_argument("backup_archive", help="Path to a backup tar.gz archive")
    restore_parser.set_defaults(func=restore)

    self_update_parser = subparsers.add_parser("self-update", help="Update the DoomDeck command installed by install.sh")
    self_update_parser.add_argument("--check", action="store_true", help="Show the current source path and update archive without downloading")
    self_update_parser.add_argument("--dry-run", action="store_true", help="Print intended update actions without downloading or writing files")
    self_update_parser.add_argument("--verbose", action="store_true", help="Enable debug logging to console")
    self_update_parser.add_argument(
        "--repo-url",
        default=DEFAULT_SELF_UPDATE_REPO_URL,
        help="GitHub repository URL used to build the default source archive URL",
    )
    self_update_parser.add_argument(
        "--ref",
        default=DEFAULT_SELF_UPDATE_REF,
        help="Branch name used to build the default source archive URL",
    )
    self_update_parser.add_argument("--archive-url", help="Explicit DoomDeck source archive URL override")
    self_update_parser.add_argument("--install-dir", help="DoomDeck source install directory override")
    self_update_parser.set_defaults(func=self_update)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    except DoomDeckError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # Defensive: still surface unexpected stack details for automation logs.
        print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
        if getattr(args, "verbose", False):
            raise
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
