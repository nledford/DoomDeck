"""Application services for installing WAD payloads downloaded from ModDB."""
from __future__ import annotations

import logging
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from doomdeck.application.ports import Downloader, ModDBSource, Workspace
from doomdeck.domain.downloads import MODDB_DOWNLOAD_HOSTS
from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure.archives import (
    common_zip_toplevel,
    normalized_zip_member_name,
)
from doomdeck.infrastructure.files import files_equal

MODDB_WAD_PAYLOAD_SUFFIXES = {".wad", ".pk3"}


def _install_moddb_wad_payload(
    payload_name: str,
    write_payload: Callable[[BinaryIO], None],
    dest_dir: Path,
    workspace: Workspace,
    logger: logging.Logger,
) -> Path:
    dest = dest_dir / Path(payload_name).name.upper()
    logger.info("Install ModDB WAD payload: %s -> %s", payload_name, dest)

    def install() -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        try:
            with tmp.open("wb") as handle:
                write_payload(handle)
            if dest.exists() and files_equal(tmp, dest):
                tmp.unlink()
                logger.info("ModDB WAD payload already installed: %s", dest)
                return
            if dest.exists():
                workspace.backup(dest, label=dest.name)
            tmp.replace(dest)
        except Exception:
            if tmp.exists():
                tmp.unlink()
            raise

    workspace.apply_change(install)
    return dest


def _install_direct_moddb_wad_payload(
    src: Path,
    dest_dir: Path,
    workspace: Workspace,
    logger: logging.Logger,
) -> list[Path]:
    def copy_direct_payload(handle: BinaryIO) -> None:
        with src.open("rb") as source_handle:
            shutil.copyfileobj(source_handle, handle)

    return [_install_moddb_wad_payload(src.name, copy_direct_payload, dest_dir, workspace, logger)]


def _moddb_wad_zip_payload_infos(src: Path, source_zip: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, str]]:
    infos = [info for info in source_zip.infolist() if not info.is_dir()]
    prefix = common_zip_toplevel(info.filename for info in infos)
    payload_infos: list[tuple[zipfile.ZipInfo, str]] = []
    for info in infos:
        raw_suffix = Path(info.filename).suffix.lower()
        if raw_suffix not in MODDB_WAD_PAYLOAD_SUFFIXES:
            continue
        normalized = normalized_zip_member_name(info.filename, prefix)
        if normalized is None:
            raise DoomDeckError(f"Unsafe path in ModDB WAD archive: {info.filename}")
        payload_infos.append((info, normalized))
    if not payload_infos:
        raise DoomDeckError(f"ModDB WAD archive has no .wad/.pk3 payload: {src}")
    return payload_infos


def _install_moddb_wad_zip(
    src: Path,
    dest_dir: Path,
    workspace: Workspace,
    logger: logging.Logger,
) -> list[Path]:
    installed: list[Path] = []
    with zipfile.ZipFile(src) as source_zip:
        for info, normalized in _moddb_wad_zip_payload_infos(src, source_zip):

            def copy_zip_payload(handle: BinaryIO, member: zipfile.ZipInfo = info) -> None:
                with source_zip.open(member) as source_handle:
                    shutil.copyfileobj(source_handle, handle)

            installed.append(_install_moddb_wad_payload(normalized, copy_zip_payload, dest_dir, workspace, logger))
    return installed


def install_moddb_wad_archive(
    src: Path,
    dest_dir: Path,
    workspace: Workspace,
    logger: logging.Logger,
    *,
    dry_run: bool = False,
) -> list[Path]:
    """Install .wad/.pk3 payloads from a ModDB download.

    `dry_run` only tolerates a missing download, because a dry run skips downloading it.
    """
    direct_payload = src.suffix.lower() in MODDB_WAD_PAYLOAD_SUFFIXES
    if not src.exists():
        if not dry_run:
            raise DoomDeckError(f"ModDB WAD download is missing: {src}")
        if not direct_payload:
            # The dry run did not download the archive, so its payloads cannot be listed yet.
            logger.info("Install ModDB WAD archive payloads after download: %s -> %s", src, dest_dir)
            return []

    if direct_payload:
        return _install_direct_moddb_wad_payload(src, dest_dir, workspace, logger)

    if not zipfile.is_zipfile(src):
        raise DoomDeckError(f"ModDB WAD file should be a .wad/.pk3/.zip, got: {src}")

    return _install_moddb_wad_zip(src, dest_dir, workspace, logger)


def install_moddb_wad_urls(
    page_urls: list[str],
    downloads_dir: Path,
    pwads_dir: Path,
    workspace: Workspace,
    logger: logging.Logger,
    *,
    moddb: ModDBSource,
    downloader: Downloader,
    dry_run: bool,
    force_download: bool = False,
) -> list[Path]:
    installed: list[Path] = []
    for page_url in page_urls:
        selected = moddb.wad_download(page_url)
        downloaded = downloader.download(
            selected.download_url,
            downloads_dir / selected.filename,
            force=force_download,
            headers={"Referer": selected.page_url},
            allowed_hosts=MODDB_DOWNLOAD_HOSTS,
            expected_md5=selected.md5 or None,
        )
        installed.extend(install_moddb_wad_archive(downloaded, pwads_dir, workspace, logger, dry_run=dry_run))
    return installed
