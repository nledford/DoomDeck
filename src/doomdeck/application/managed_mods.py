"""Managed mod installation use cases."""
from __future__ import annotations

import json
import logging
import shutil
import zipfile
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TypeVar

from doomdeck.application.ports import Clock, Workspace
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.mods import (
    BRUTAL_DOOM_MOD,
    PROJECT_BRUTALITY_MOD,
    InstalledModMetadata,
    ManagedModMetadataDocument,
    ModSource,
)
from doomdeck.domain.schemas import validate_document
from doomdeck.infrastructure.archives import (
    choose_payload_member,
    common_zip_toplevel,
    normalized_zip_member_name,
    zip_contains_markers,
)
from doomdeck.infrastructure.files import sha256_file

SourceMetadata = Mapping[str, str] | ModSource
StageResult = TypeVar("StageResult")


def _replace_from_staged(dest: Path, workspace: Workspace, stage: Callable[[Path], StageResult]) -> StageResult:
    """Build the new payload next to `dest`, back up `dest` if the payload differs, then swap it in."""
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    try:
        result = stage(tmp)
        workspace.backup(dest, label=dest.name, replacement=tmp)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return result


def read_managed_mod_metadata(metadata_path: Path) -> ManagedModMetadataDocument | None:
    """Return the metadata DoomDeck wrote at `metadata_path`, or None when it is missing, unreadable, or not in DoomDeck's format."""
    try:
        data = json.loads(metadata_path.read_text(encoding="utf-8"))
        return validate_document(ManagedModMetadataDocument, data, f"Managed mod metadata {metadata_path}")
    except (OSError, ValueError, DoomDeckError):
        return None


def metadata_matches(metadata_path: Path, expected: dict[str, str], keys: Iterable[str]) -> bool:
    metadata = read_managed_mod_metadata(metadata_path)
    return metadata is not None and metadata.matches(expected, keys)


def installed_payload_matches(installed_path: Path, metadata_path: Path) -> bool:
    if not installed_path.is_file():
        return False
    metadata = read_managed_mod_metadata(metadata_path)
    expected_sha = metadata.installed_sha256 if metadata is not None else None
    if not expected_sha:
        return False
    try:
        return sha256_file(installed_path) == expected_sha
    except OSError:
        return False


def _reuse_current_payload(
    dest: Path,
    metadata_path: Path,
    source_sha: str,
    source: SourceMetadata,
    workspace: Workspace,
    logger: logging.Logger,
    label: str,
) -> bool:
    metadata = read_managed_mod_metadata(metadata_path)
    if metadata is None or metadata.source_sha256 != source_sha or not installed_payload_matches(dest, metadata_path):
        return False

    source_metadata = source.as_metadata() if isinstance(source, ModSource) else dict(source)
    if not metadata.matches(source_metadata, source_metadata):
        workspace.write_text(metadata_path, json.dumps({**metadata.root, **source_metadata}, indent=2) + "\n")
        logger.info("Refresh %s source metadata: %s", label, metadata_path)
    logger.info("%s already current: %s", label, dest)
    return True


def install_project_brutality_archive(
    src: Path,
    dest: Path,
    metadata_path: Path,
    workspace: Workspace,
    logger: logging.Logger,
    source: SourceMetadata,
    force: bool = False,
    *,
    clock: Clock,
    dry_run: bool = False,
) -> Path:
    """Install Project Brutality from a downloaded or supplied archive.

    `dry_run` only tolerates a missing source, because a dry run skips the download.
    """
    if not src.exists() and not dry_run:
        raise DoomDeckError(f"Project Brutality download is missing: {src}")
    source_sha = sha256_file(src) if src.exists() else ""
    if (
        dest.exists()
        and metadata_path.exists()
        and not force
        and _reuse_current_payload(dest, metadata_path, source_sha, source, workspace, logger, "Project Brutality")
    ):
        return dest

    logger.info("Install Project Brutality archive: %s -> %s", src, dest)

    def stage(tmp: Path) -> None:
        if src.suffix.lower() == ".wad" or not zipfile.is_zipfile(src):
            shutil.copy2(src, tmp)
        else:
            _repack_project_brutality_zip(src, tmp)

    def install() -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        _replace_from_staged(dest, workspace, stage)

        metadata = InstalledModMetadata(
            mod=PROJECT_BRUTALITY_MOD,
            installed=dest,
            installed_sha256=sha256_file(dest),
            source_sha256=source_sha,
            source=source,
            generated_at=clock.now().isoformat(timespec="seconds"),
        ).as_json_object()
        workspace.write_text(metadata_path, json.dumps(metadata, indent=2) + "\n")

    workspace.apply_change(install)
    return dest


def _repack_project_brutality_zip(src: Path, staged: Path) -> None:
    with zipfile.ZipFile(src) as source_zip:
        infos = [info for info in source_zip.infolist() if not info.is_dir()]
        if not infos:
            raise DoomDeckError(f"Project Brutality archive has no files: {src}")
        prefix = common_zip_toplevel(info.filename for info in infos)
        with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as out_zip:
            written = 0
            for info in infos:
                new_name = normalized_zip_member_name(info.filename, prefix)
                if not new_name:
                    continue
                out_info = zipfile.ZipInfo(new_name, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.compress_type = zipfile.ZIP_DEFLATED
                out_zip.writestr(out_info, source_zip.read(info))
                written += 1
            if written == 0:
                raise DoomDeckError(f"Project Brutality archive had no safe file entries: {src}")


def install_brutal_doom_archive(
    src: Path,
    dest: Path,
    metadata_path: Path,
    workspace: Workspace,
    logger: logging.Logger,
    source: SourceMetadata,
    force: bool = False,
    *,
    clock: Clock,
    dry_run: bool = False,
) -> Path:
    """Install Brutal Doom from a downloaded or supplied archive.

    `dry_run` only tolerates a missing source, because a dry run skips the download.
    """
    if not src.exists() and not dry_run:
        raise DoomDeckError(f"Brutal Doom download is missing: {src}")
    source_sha = sha256_file(src) if src.exists() else ""
    if (
        dest.exists()
        and metadata_path.exists()
        and not force
        and _reuse_current_payload(dest, metadata_path, source_sha, source, workspace, logger, "Brutal Doom")
    ):
        return dest

    logger.info("Install Brutal Doom archive: %s -> %s", src, dest)

    def install() -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload_member = _replace_from_staged(dest, workspace, lambda staged: _stage_brutal_doom_payload(src, staged))

        metadata = InstalledModMetadata(
            mod=BRUTAL_DOOM_MOD,
            installed=dest,
            installed_sha256=sha256_file(dest),
            payload_member=payload_member,
            source_sha256=source_sha,
            source=source,
            generated_at=clock.now().isoformat(timespec="seconds"),
        ).as_json_object()
        workspace.write_text(metadata_path, json.dumps(metadata, indent=2) + "\n")

    workspace.apply_change(install)
    return dest


def _stage_brutal_doom_payload(src: Path, staged: Path) -> str:
    payload_member = ""
    if src.suffix.lower() in {".pk3", ".wad"}:
        shutil.copy2(src, staged)
    elif zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as source_zip:
            infos = [info for info in source_zip.infolist() if not info.is_dir()]
            chosen = choose_payload_member(infos)
            if chosen:
                payload_member = chosen.filename
                with source_zip.open(chosen) as source_handle, staged.open("wb") as dest_handle:
                    shutil.copyfileobj(source_handle, dest_handle)
            elif zip_contains_markers(src, {"gameinfo.txt"}):
                shutil.copy2(src, staged)
            else:
                raise DoomDeckError(f"Brutal Doom archive has no .pk3/.wad payload: {src}")
    else:
        raise DoomDeckError(f"Brutal Doom file should be a .pk3/.wad/.zip, got: {src}")
    return payload_member
