"""Resolve managed mods from local files, existing installs, or upstream sources."""
from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Protocol

from doomdeck.application.managed_mods import (
    SourceMetadata,
    install_brutal_doom_archive,
    install_project_brutality_archive,
    installed_payload_matches,
    metadata_matches,
)
from doomdeck.application.ports import (
    Clock,
    Downloader,
    ModDBSource,
    ReleaseSource,
    Workspace,
)
from doomdeck.domain.downloads import (
    GITHUB_RELEASE_OR_ZIPBALL_HOSTS,
    MODDB_DOWNLOAD_HOSTS,
    safe_download_name,
)
from doomdeck.domain.models import Dirs, DoomDeckError
from doomdeck.domain.mods import (
    BRUTAL_DOOM_MOD,
    PROJECT_BRUTALITY_MOD,
    ManagedMod,
    ModSource,
)

PROJECT_BRUTALITY_REPO = "pa1nki113r/Project_Brutality"
MOD_ARCHIVE_SUFFIXES = {".pk3", ".wad", ".zip"}


@dataclasses.dataclass(frozen=True)
class ModRequest:
    """How the user asked DoomDeck to provide one managed mod."""

    file: Path | None = None
    url: str | None = None
    skip: bool = False
    skip_downloads: bool = False
    force_download: bool = False
    # A dry run skips downloads, so installers accept a missing download; writes go through the Workspace.
    dry_run: bool = False
    channel: str = "latest"


@dataclasses.dataclass(frozen=True)
class UpstreamSources:
    """Upstream ports that installs download tools, mods, and WADs from."""

    downloader: Downloader
    releases: ReleaseSource
    moddb: ModDBSource


class ModArchiveInstaller(Protocol):
    def __call__(
        self,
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
    ) -> Path: ...


@dataclasses.dataclass(frozen=True)
class _ModContext:
    flow: _ManagedModFlow
    request: ModRequest
    dirs: Dirs
    workspace: Workspace
    clock: Clock
    logger: logging.Logger
    sources: UpstreamSources

    @property
    def directory(self) -> Path:
        return self.flow.directory(self.dirs)

    @property
    def canonical(self) -> Path:
        return self.flow.mod.alias_path(self.directory)

    @property
    def metadata_path(self) -> Path:
        return self.flow.mod.metadata_path(self.directory)

    def install(self, archive: Path, source: ModSource, *, force: bool) -> Path:
        return self.flow.install_archive(
            archive,
            self.canonical,
            self.metadata_path,
            self.workspace,
            self.logger,
            source,
            force,
            clock=self.clock,
            dry_run=self.request.dry_run,
        )

    def download(
        self,
        url: str,
        filename: str,
        *,
        force: bool,
        headers: dict[str, str] | None = None,
        allowed_hosts: Iterable[str] | None = None,
        expected_size: int | None = None,
        expected_sha256: str | None = None,
        expected_md5: str | None = None,
    ) -> Path:
        return self.sources.downloader.download(
            url,
            self.dirs.downloads / filename,
            force=force,
            headers=headers,
            allowed_hosts=allowed_hosts,
            expected_size=expected_size,
            expected_sha256=expected_sha256,
            expected_md5=expected_md5,
        )


@dataclasses.dataclass(frozen=True)
class _ManagedModFlow:
    mod: ManagedMod
    directory: Callable[[Dirs], Path]
    file_option: str
    skip_action: str
    explicit_url_fallback_name: str
    explicit_url_source: Callable[[str, str], ModSource]
    install_archive: ModArchiveInstaller
    alias_existing_candidates: bool
    upstream: Callable[[_ModContext], Path | None]


def resolve_managed_mod(
    mod: ManagedMod,
    request: ModRequest,
    dirs: Dirs,
    workspace: Workspace,
    logger: logging.Logger,
    *,
    clock: Clock,
    sources: UpstreamSources,
) -> Path | None:
    flow = _FLOWS[mod]
    context = _ModContext(flow, request, dirs, workspace, clock, logger, sources)
    canonical = context.canonical
    name = mod.name

    if request.file:
        src = request.file
        if not src.exists():
            raise DoomDeckError(f"{flow.file_option} does not exist: {src}")
        if src.suffix.lower() not in MOD_ARCHIVE_SUFFIXES:
            raise DoomDeckError(f"{name} file should be a .pk3/.wad/.zip, got: {src}")
        return context.install(src, ModSource.local_file(src), force=True)

    if request.skip:
        if canonical.exists():
            logger.info("Skipping %s %s; using existing %s", name, flow.skip_action, canonical)
            return canonical
        logger.info("Skipping %s %s", name, flow.skip_action)
        return None

    if request.skip_downloads and not request.url:
        if canonical.exists():
            logger.info("Skipping downloads; using existing %s file %s", name, canonical)
            return canonical
        if flow.alias_existing_candidates:
            candidate = _alias_existing_candidate(context)
            if candidate:
                logger.info("Skipping downloads; aliased existing %s file %s", name, candidate)
                return candidate
        logger.warning("Skipping downloads and %s is not installed: %s", name, canonical)
        return None

    if request.url:
        asset_name = safe_download_name(request.url, flow.explicit_url_fallback_name)
        source = flow.explicit_url_source(request.url, asset_name)
        downloaded = context.download(request.url, asset_name, force=request.force_download)
        return context.install(downloaded, source, force=request.force_download)

    return flow.upstream(context)


def _alias_existing_candidate(context: _ModContext) -> Path | None:
    canonical = context.canonical
    candidates = sorted(
        [
            p
            for p in context.directory.glob("*")
            if p.is_file() and p.resolve() != canonical.resolve() and p.suffix.lower() in MOD_ARCHIVE_SUFFIXES
        ],
        key=lambda p: ("brutal" in p.name.lower(), p.stat().st_mtime),
        reverse=True,
    )
    if not candidates:
        return None
    context.install(candidates[0], ModSource.local_existing(candidates[0]), force=False)
    return canonical


def _brutal_doom_from_moddb(context: _ModContext) -> Path | None:
    request = context.request
    logger = context.logger
    canonical = context.canonical
    metadata_path = context.metadata_path
    try:
        selected = context.sources.moddb.brutal_doom_download(request.channel)
    except DoomDeckError as exc:
        if canonical.exists():
            logger.warning("Could not check Brutal Doom updates automatically; using existing alias: %s", exc)
            return canonical
        logger.warning("Could not install Brutal Doom automatically: %s", exc)
        return None

    source = ModSource.moddb(
        channel=request.channel,
        title=selected.title,
        page_url=selected.page_url,
        filename=selected.filename,
        updated=selected.updated,
        md5=selected.md5,
    )
    compare_keys = ["source_type", "source_channel", "source_page_url", "source_filename", "source_updated", "source_md5"]
    already_current = (
        canonical.exists()
        and metadata_matches(metadata_path, source.as_metadata(), compare_keys)
        and installed_payload_matches(canonical, metadata_path)
    )
    if already_current and not request.force_download:
        logger.info("Brutal Doom already current from ModDB: %s", canonical)
        return canonical

    downloaded = context.download(
        selected.download_url,
        selected.filename,
        force=request.force_download or not already_current,
        headers={"Referer": selected.page_url},
        allowed_hosts=MODDB_DOWNLOAD_HOSTS,
        expected_md5=selected.md5 or None,
    )
    return context.install(
        downloaded,
        ModSource.moddb(
            channel=request.channel,
            title=selected.title,
            page_url=selected.page_url,
            filename=selected.filename,
            updated=selected.updated,
            md5=selected.md5,
            download_url=selected.download_url,
        ),
        force=request.force_download or not already_current,
    )


def _project_brutality_from_github(context: _ModContext) -> Path | None:
    request = context.request
    asset = context.sources.releases.project_brutality_asset(PROJECT_BRUTALITY_REPO)
    downloaded = context.download(
        asset.url,
        safe_download_name(asset.name, "Project_Brutality.zip"),
        force=request.force_download,
        allowed_hosts=GITHUB_RELEASE_OR_ZIPBALL_HOSTS,
        expected_size=asset.size,
        expected_sha256=asset.sha256,
    )
    return context.install(downloaded, ModSource.github(url=asset.url, tag=asset.tag_name), force=request.force_download)


_FLOWS: dict[ManagedMod, _ManagedModFlow] = {
    BRUTAL_DOOM_MOD: _ManagedModFlow(
        mod=BRUTAL_DOOM_MOD,
        directory=lambda dirs: dirs.brutal,
        file_option="--brutal-doom-file",
        skip_action="update",
        explicit_url_fallback_name="brutal-doom.zip",
        explicit_url_source=ModSource.explicit_url,
        install_archive=install_brutal_doom_archive,
        alias_existing_candidates=True,
        upstream=_brutal_doom_from_moddb,
    ),
    PROJECT_BRUTALITY_MOD: _ManagedModFlow(
        mod=PROJECT_BRUTALITY_MOD,
        directory=lambda dirs: dirs.project_brutality,
        file_option="--project-brutality-file",
        skip_action="download",
        explicit_url_fallback_name="Project_Brutality.zip",
        explicit_url_source=lambda url, _filename: ModSource.github(url=url, tag="explicit-url"),
        install_archive=install_project_brutality_archive,
        alias_existing_candidates=False,
        upstream=_project_brutality_from_github,
    ),
}
