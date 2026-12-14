"""Install Windows tools that run under Proton from GitHub release archives."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from doomdeck.application.ports import Clock
from doomdeck.application.release_assets import fetch_windows_release_asset
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.timestamps import unique_stamp
from doomdeck.infrastructure.archives import safe_extract_zip
from doomdeck.infrastructure.downloads import download_url
from doomdeck.infrastructure.files import backup_path
from doomdeck.infrastructure.github_api import GITHUB_RELEASE_ASSET_HOSTS
from doomdeck.infrastructure.moddb import safe_download_name


def install_windows_app_from_github(
    repo: str,
    target_dir: Path,
    expected_exe: str,
    *,
    explicit_url: str | None,
    downloads_dir: Path,
    backups_dir: Path,
    skip_downloads: bool,
    force_download: bool,
    dry_run: bool,
    user_agent: str,
    logger: logging.Logger,
    clock: Clock,
) -> Path | None:
    exe_path = target_dir / expected_exe
    if skip_downloads and not explicit_url:
        if exe_path.exists():
            logger.info("Skipping download; using existing Windows app %s", exe_path)
            return exe_path
        logger.warning("Skipping download and target does not exist: %s", exe_path)
        return None
    if explicit_url:
        asset_name = safe_download_name(explicit_url, f"{repo.split('/')[-1]}.zip")
        url = explicit_url
        expected_size = None
        expected_sha256 = None
        allowed_hosts = None
    else:
        asset = fetch_windows_release_asset(repo, logger, user_agent)
        if not asset.sha256:
            raise DoomDeckError(f"GitHub release asset for {repo} did not include a SHA-256 digest: {asset.name}")
        asset_name = safe_download_name(asset.name, f"{repo.split('/')[-1]}.zip")
        url = asset.url
        expected_size = asset.size
        expected_sha256 = asset.sha256
        allowed_hosts = GITHUB_RELEASE_ASSET_HOSTS
    downloaded = download_url(
        url,
        downloads_dir / asset_name,
        dry_run,
        logger,
        force=force_download,
        allowed_hosts=allowed_hosts,
        expected_size=expected_size,
        expected_sha256=expected_sha256,
        user_agent=user_agent,
    )
    if dry_run:
        return exe_path
    install_windows_app_archive(downloaded, target_dir, expected_exe, backups_dir, logger, clock)
    return exe_path


def install_windows_app_archive(
    archive_path: Path,
    target_dir: Path,
    expected_exe: str,
    backups_dir: Path,
    logger: logging.Logger,
    clock: Clock,
) -> None:
    temp_dir = target_dir.parent / f".{target_dir.name}.extract-{unique_stamp(clock.now())}"
    if temp_dir.exists():
        shutil.rmtree(temp_dir)
    logger.info("Extract Windows app archive: %s -> %s", archive_path, temp_dir)
    try:
        safe_extract_zip(archive_path, temp_dir)
        exe_path = temp_dir / expected_exe
        if not exe_path.exists():
            raise DoomDeckError(f"Windows archive did not contain expected executable {expected_exe}: {archive_path}")
        if target_dir.exists() or target_dir.is_symlink():
            backup_path(target_dir, backups_dir, dry_run=False, logger=logger, label=target_dir.name)
            if target_dir.is_dir() and not target_dir.is_symlink():
                shutil.rmtree(target_dir)
            else:
                target_dir.unlink()
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(temp_dir), str(target_dir))
    except Exception:
        if temp_dir.exists():
            shutil.rmtree(temp_dir)
        raise
