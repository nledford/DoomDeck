"""Install Windows tools that run under Proton from GitHub release archives."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from doomdeck.application.ports import Clock, Downloader, ReleaseSource, Workspace
from doomdeck.domain.downloads import GITHUB_RELEASE_ASSET_HOSTS, safe_download_name
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.timestamps import unique_stamp
from doomdeck.infrastructure.archives import safe_extract_zip


def install_windows_app_from_github(
    repo: str,
    target_dir: Path,
    expected_exe: str,
    *,
    explicit_url: str | None,
    downloads_dir: Path,
    skip_downloads: bool,
    force_download: bool,
    releases: ReleaseSource,
    downloader: Downloader,
    workspace: Workspace,
    logger: logging.Logger,
    clock: Clock,
    user_files: tuple[str, ...] = (),
) -> Path | None:
    """Install the app's latest Windows release into `target_dir`.

    `user_files` names files the app writes beside its executable; an update keeps the user's copies.
    """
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
        asset = releases.windows_zip_asset(repo)
        if not asset.sha256:
            raise DoomDeckError(f"GitHub release asset for {repo} did not include a SHA-256 digest: {asset.name}")
        asset_name = safe_download_name(asset.name, f"{repo.split('/')[-1]}.zip")
        url = asset.url
        expected_size = asset.size
        expected_sha256 = asset.sha256
        allowed_hosts = GITHUB_RELEASE_ASSET_HOSTS
    downloaded = downloader.download(
        url,
        downloads_dir / asset_name,
        force=force_download,
        allowed_hosts=allowed_hosts,
        expected_size=expected_size,
        expected_sha256=expected_sha256,
    )
    workspace.apply_change(
        lambda: install_windows_app_archive(downloaded, target_dir, expected_exe, workspace, logger, clock, user_files)
    )
    return exe_path


def install_windows_app_archive(
    archive_path: Path,
    target_dir: Path,
    expected_exe: str,
    workspace: Workspace,
    logger: logging.Logger,
    clock: Clock,
    user_files: tuple[str, ...] = (),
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
        for name in user_files:
            _keep_user_file(target_dir / name, temp_dir / name, logger)
        if target_dir.exists() or target_dir.is_symlink():
            workspace.backup(target_dir, label=target_dir.name)
            workspace.remove(target_dir)
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(temp_dir), str(target_dir))
    except Exception:
        if temp_dir.exists():
            shutil.rmtree(temp_dir)
        raise


def _keep_user_file(current: Path, extracted: Path, logger: logging.Logger) -> None:
    """Copy the user's file over the release's copy; a symlink stays a link and is not followed."""
    if not (current.is_file() or current.is_symlink()):
        return
    if extracted.exists() or extracted.is_symlink():
        extracted.unlink()
    shutil.copy2(current, extracted, follow_symlinks=False)
    logger.info("Keep user file across the update: %s", current)
