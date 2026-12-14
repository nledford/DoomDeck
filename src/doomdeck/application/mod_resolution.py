"""Resolve managed mods from local files, existing installs, or upstream sources."""
from __future__ import annotations

import dataclasses
import logging
import re
import urllib.error
import urllib.parse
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
from doomdeck.application.ports import Clock, Workspace
from doomdeck.domain.models import Dirs, DoomDeckError
from doomdeck.domain.mods import (
    BRUTAL_DOOM_MOD,
    PROJECT_BRUTALITY_MOD,
    ManagedMod,
    ModSource,
)
from doomdeck.infrastructure.downloads import download_url
from doomdeck.infrastructure.github_api import (
    GITHUB_RELEASE_OR_ZIPBALL_HOSTS,
    GitHubAsset,
    GitHubReleaseAssetPayload,
    request_github_json,
    validate_github_commit_payload,
    validate_github_release_payload,
    validate_github_repository_payload,
)
from doomdeck.infrastructure.moddb import (
    MODDB_DOWNLOAD_HOSTS,
    safe_download_name,
    select_brutal_doom_download,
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
    user_agent: str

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
        return download_url(
            url,
            self.dirs.downloads / filename,
            self.request.dry_run,
            self.logger,
            force=force,
            headers=headers,
            allowed_hosts=allowed_hosts,
            expected_size=expected_size,
            expected_sha256=expected_sha256,
            expected_md5=expected_md5,
            user_agent=self.user_agent,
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
    user_agent: str,
) -> Path | None:
    flow = _FLOWS[mod]
    context = _ModContext(flow, request, dirs, workspace, clock, logger, user_agent)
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
        selected = select_brutal_doom_download(request.channel, logger, user_agent=context.user_agent)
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
    asset = select_project_brutality_download(context.logger, context.user_agent)
    downloaded = context.download(
        asset.url,
        safe_download_name(asset.name, "Project_Brutality.zip"),
        force=request.force_download,
        allowed_hosts=GITHUB_RELEASE_OR_ZIPBALL_HOSTS,
        expected_size=asset.size,
        expected_sha256=asset.sha256,
    )
    return context.install(downloaded, ModSource.github(url=asset.url, tag=asset.tag_name), force=request.force_download)


def select_project_brutality_download(logger: logging.Logger, user_agent: str) -> GitHubAsset:
    try:
        release_payload = request_github_json(
            f"https://api.github.com/repos/{PROJECT_BRUTALITY_REPO}/releases/latest",
            user_agent,
        )
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise DoomDeckError(f"Could not read Project Brutality release metadata: {exc}") from exc
        release_payload = {}
    release = validate_github_release_payload(release_payload, PROJECT_BRUTALITY_REPO)
    tag_name = release.label

    ranked = sorted(release.assets, key=_project_brutality_asset_score, reverse=True)
    if ranked and _project_brutality_asset_score(ranked[0]) > 0 and ranked[0].digest:
        chosen = ranked[0]
        logger.info("Selected Project Brutality release asset: %s", chosen.name)
        return GitHubAsset(
            name=chosen.name,
            url=chosen.browser_download_url,
            size=chosen.size,
            tag_name=tag_name,
            sha256=chosen.digest.removeprefix("sha256:") if chosen.digest else None,
        )

    ref = release.label if release_payload else ""
    if not ref:
        repo_meta = validate_github_repository_payload(
            request_github_json(
                f"https://api.github.com/repos/{PROJECT_BRUTALITY_REPO}",
                user_agent,
            ),
            PROJECT_BRUTALITY_REPO,
        )
        ref = repo_meta.default_branch or "master"
        tag_name = ref
    commit = validate_github_commit_payload(
        request_github_json(
            f"https://api.github.com/repos/{PROJECT_BRUTALITY_REPO}/commits/{urllib.parse.quote(ref, safe='')}",
            user_agent,
        ),
        PROJECT_BRUTALITY_REPO,
    )
    zipball_url = f"https://api.github.com/repos/{PROJECT_BRUTALITY_REPO}/zipball/{commit.sha}"
    fallback_name = f"Project_Brutality-{safe_download_name(tag_name, 'latest')}-{commit.sha}.zip"
    logger.info("Using Project Brutality source zipball: %s", tag_name)
    return GitHubAsset(name=fallback_name, url=str(zipball_url), size=None, tag_name=tag_name)


def _project_brutality_asset_score(asset: GitHubReleaseAssetPayload) -> int:
    lower = asset.name.lower()
    value = 0
    if lower.endswith(".pk3"):
        value += 120
    if lower.endswith(".zip"):
        value += 80
    if lower.endswith(".wad"):
        value += 60
    compact = lower.replace("_", "").replace("-", "")
    if "projectbrutality" in compact:
        value += 50
    if re.search(r"\bpb\b", lower):
        value += 20
    if any(token in lower for token in ["source", "src", "windows", ".exe", ".txt"]):
        value -= 50
    return value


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
