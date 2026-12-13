"""Application services for finding Doom WAD files in an installed game."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Optional

from doomdeck.application.steam_discovery import find_steam_app_install_dir
from doomdeck.domain.games import GAMES
from doomdeck.domain.wads import DEFAULT_PRESET_IWADS, IWAD_CANONICAL_NAMES, is_excluded_wad_name
from doomdeck.domain.models import Dirs, SteamInfo
from doomdeck.infrastructure.files import backup_path, files_equal


def score_iwad_candidate(path: Path) -> tuple[int, float]:
    parts = [p.lower() for p in path.parts]
    score = 0
    if "rerelease" in parts:
        score += 50
    if "base" in parts:
        score += 40
    if "dosbox" in parts:
        score += 10
    if any(part in {"soundtrack", "music", "manual"} for part in parts):
        score -= 100
    try:
        size = path.stat().st_size
        mtime = path.stat().st_mtime
    except OSError:
        size = 0
        mtime = 0.0
    if size > 1_000_000:
        score += 10
    return score, mtime


def find_wads_in_install(
    install_dir: Optional[Path], logger: logging.Logger, *, include_addons: bool = True,
) -> tuple[dict[str, Path], dict[str, Path]]:
    found_iwads: dict[str, list[Path]] = {name: [] for name in IWAD_CANONICAL_NAMES}
    found_pwads: dict[str, list[Path]] = {}
    companions = {name for game in GAMES for name in game.companions}
    if not install_dir or not install_dir.exists():
        return {}, {}
    for file_path in install_dir.rglob("*"):
        if not file_path.is_file():
            continue
        name = file_path.name.lower()
        if file_path.suffix.lower() != ".wad" or is_excluded_wad_name(name):
            continue
        if name in found_iwads:
            found_iwads[name].append(file_path)
        elif include_addons and name not in companions:
            found_pwads.setdefault(name, []).append(file_path)

    def candidate_key(path: Path) -> tuple[int, float, str]:
        score, mtime = score_iwad_candidate(path)
        return -score, -mtime, str(path)

    best: dict[str, Path] = {}
    for name, candidates in found_iwads.items():
        if not candidates:
            continue
        chosen = min(candidates, key=candidate_key)
        best[name] = chosen.resolve()
        logger.info("Selected IWAD %s from %s", name, chosen)

    extras: dict[str, Path] = {}
    for name, candidates in found_pwads.items():
        chosen = min(candidates, key=candidate_key)
        extras[name] = chosen.resolve()
        logger.info("Selected add-on WAD %s from %s", name, chosen)
    return best, extras


def find_managed_iwad(directory: Path, name: str) -> Path | None:
    canonical = directory / name.upper()
    if canonical.is_file():
        return canonical
    return next(
        (path for path in sorted(directory.glob("*")) if path.is_file() and path.name.casefold() == name.casefold()),
        None,
    )


def copy_wads(
    wads: dict[str, Path],
    dest_dir: Path,
    backups_dir: Path,
    dry_run: bool,
    logger: logging.Logger,
    label: str,
    overwrite_existing: bool = True,
) -> None:
    for name, src in wads.items():
        dest = next(
            (path for path in sorted(dest_dir.glob("*")) if path.name.casefold() == name.casefold()),
            dest_dir / name.upper(),
        )
        if dest.exists() and files_equal(src, dest):
            logger.info("%s already copied: %s", label, dest)
            continue
        if dest.exists() and not overwrite_existing:
            logger.warning("Preserving existing %s with same name; skipping copy from %s: %s", label, src, dest)
            continue
        if dest.exists():
            backup_path(dest, backups_dir, dry_run, logger, label=dest.name)
        logger.info("Copy %s: %s -> %s", label, src, dest)
        if not dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)


def copy_iwads(iwads: dict[str, Path], dirs: Dirs, dry_run: bool, logger: logging.Logger) -> None:
    copy_wads(iwads, dirs.iwads, dirs.backups, dry_run, logger, "IWAD")


def copy_addon_wads(wads: dict[str, Path], dirs: Dirs, dry_run: bool, logger: logging.Logger) -> None:
    copy_wads(wads, dirs.pwads, dirs.backups, dry_run, logger, "add-on WAD", overwrite_existing=False)


def import_game_sources(
    steam: SteamInfo,
    game_dirs: list[Path],
    dirs: Dirs,
    dry_run: bool,
    logger: logging.Logger,
) -> None:
    """Import owned game data, keeping add-ons exclusive to the Doom Steam install."""
    sources: list[tuple[Path, bool]] = []
    if steam.app_install_dir:
        sources.append((steam.app_install_dir, True))
    appids = dict.fromkeys(appid for game in GAMES for appid in game.steam_app_ids)
    for appid in appids:
        for library in steam.library_folders:
            install_dir = find_steam_app_install_dir([library], appid, logger)
            if install_dir:
                sources.append((install_dir, False))
    sources.extend((path, False) for path in game_dirs)

    seen: set[Path] = set()
    found_any = False
    selected_strife: dict[str, Path] = {}
    for source, include_addons in sources:
        source = source.expanduser().resolve()
        if source in seen:
            continue
        seen.add(source)
        if not source.is_dir():
            logger.warning("Game data directory not found: %s", source)
            continue
        iwads, addons = find_wads_in_install(source, logger, include_addons=include_addons)
        if not iwads:
            logger.warning("No supported IWADs found under %s", source)
        found_any |= bool(iwads)
        # Only associate companions with an IWAD actually selected for the managed directory.
        for name in ("strife1.wad", "sve.wad"):
            candidate = iwads.get(name)
            existing = find_managed_iwad(dirs.iwads, name)
            if candidate and name not in selected_strife and (existing is None or files_equal(candidate, existing)):
                selected_strife[name] = candidate
        doom_iwads = {name: path for name, path in iwads.items() if include_addons and name in DEFAULT_PRESET_IWADS}
        other_iwads = {name: path for name, path in iwads.items() if name not in doom_iwads}
        copy_iwads(doom_iwads, dirs, dry_run, logger)
        copy_wads(other_iwads, dirs.iwads, dirs.backups, dry_run, logger, "IWAD", overwrite_existing=False)
        if include_addons:
            copy_addon_wads(addons, dirs, dry_run, logger)
    _copy_strife_voices(selected_strife, dirs, dry_run, logger)
    if not found_any:
        logger.warning("No supported game IWADs found in Steam or supplied game directories.")


def _copy_strife_voices(selected_strife: dict[str, Path], dirs: Dirs, dry_run: bool, logger: logging.Logger) -> None:
    # Prefer the base game's voices even when the expansion was discovered first.
    for name in ("strife1.wad", "sve.wad"):
        selected = selected_strife.get(name)
        if not selected:
            continue
        voices = next(
            (path for path in sorted(selected.parent.iterdir())
             if path.is_file() and path.name.casefold() == "voices.wad"),
            None,
        )
        if voices:
            copy_wads({"voices.wad": voices}, dirs.iwads, dirs.backups, dry_run, logger,
                      "game companion", overwrite_existing=False)
            return
    if selected_strife:
        logger.warning("No Strife voices.wad found alongside the selected IWADs")
