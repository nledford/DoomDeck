"""GitHub release source adapter: pick release assets and resolve commits from the GitHub API."""
from __future__ import annotations

import logging
import re
import urllib.error
import urllib.parse
from collections.abc import Callable

from doomdeck.domain.downloads import ReleaseAsset, safe_download_name
from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure.github_api import (
    GitHubReleaseAssetPayload,
    GitHubReleasePayload,
    request_github_json,
    validate_github_commit_payload,
    validate_github_release_payload,
    validate_github_repository_payload,
)


class GitHubReleaseSource:
    """Read latest releases and commits from api.github.com."""

    def __init__(self, logger: logging.Logger, user_agent: str) -> None:
        self.logger = logger
        self.user_agent = user_agent

    def windows_zip_asset(self, repo: str) -> ReleaseAsset:
        selected = select_windows_zip_release_asset(self._latest_release(repo), repo)
        self.logger.info("Selected Windows GitHub asset for %s: %s", repo, selected.name)
        return selected

    def linux_appimage_asset(self, repo: str, *, prefer_legacy_appimage: bool) -> ReleaseAsset:
        selected = select_linux_appimage_release_asset(
            self._latest_release(repo),
            repo,
            prefer_legacy_appimage=prefer_legacy_appimage,
        )
        self.logger.info("Selected GitHub asset for %s: %s", repo, selected.name)
        return selected

    def project_brutality_asset(self, repo: str) -> ReleaseAsset:
        try:
            release_payload = request_github_json(
                f"https://api.github.com/repos/{repo}/releases/latest",
                self.user_agent,
            )
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise DoomDeckError(f"Could not read Project Brutality release metadata: {exc}") from exc
            release_payload = {}
        release = validate_github_release_payload(release_payload, repo)
        tag_name = release.label

        ranked = sorted(release.assets, key=_project_brutality_asset_score, reverse=True)
        if ranked and _project_brutality_asset_score(ranked[0]) > 0 and ranked[0].digest:
            chosen = ranked[0]
            self.logger.info("Selected Project Brutality release asset: %s", chosen.name)
            return ReleaseAsset(
                name=chosen.name,
                url=chosen.browser_download_url,
                size=chosen.size,
                tag_name=tag_name,
                sha256=chosen.digest.removeprefix("sha256:") if chosen.digest else None,
            )

        ref = release.label if release_payload else ""
        if not ref:
            repo_meta = validate_github_repository_payload(
                request_github_json(f"https://api.github.com/repos/{repo}", self.user_agent),
                repo,
            )
            ref = repo_meta.default_branch or "master"
            tag_name = ref
        commit_sha = self.commit_sha(repo, ref)
        zipball_url = f"https://api.github.com/repos/{repo}/zipball/{commit_sha}"
        fallback_name = f"Project_Brutality-{safe_download_name(tag_name, 'latest')}-{commit_sha}.zip"
        self.logger.info("Using Project Brutality source zipball: %s", tag_name)
        return ReleaseAsset(name=fallback_name, url=str(zipball_url), size=None, tag_name=tag_name)

    def commit_sha(self, repo: str, ref: str, *, label: str | None = None) -> str:
        commit = validate_github_commit_payload(
            request_github_json(
                f"https://api.github.com/repos/{repo}/commits/{urllib.parse.quote(ref, safe='')}",
                self.user_agent,
            ),
            label or repo,
        )
        return commit.sha

    def _latest_release(self, repo: str) -> GitHubReleasePayload:
        return validate_github_release_payload(
            request_github_json(f"https://api.github.com/repos/{repo}/releases/latest", self.user_agent),
            repo,
        )


def select_linux_appimage_release_asset(
    release: GitHubReleasePayload,
    repo: str,
    *,
    prefer_legacy_appimage: bool,
) -> ReleaseAsset:
    return _select_release_asset(
        release,
        repo,
        minimum_score=50,
        error_label="Linux AppImage",
        scorer=_linux_appimage_score(repo, prefer_legacy_appimage),
    )


def select_windows_zip_release_asset(release: GitHubReleasePayload, repo: str) -> ReleaseAsset:
    return _select_release_asset(
        release,
        repo,
        minimum_score=120,
        error_label="Windows ZIP",
        scorer=_windows_zip_score(repo),
    )


def _select_release_asset(
    release: GitHubReleasePayload,
    repo: str,
    *,
    minimum_score: int,
    error_label: str,
    scorer: Callable[[GitHubReleaseAssetPayload], int],
) -> ReleaseAsset:
    tag_name = release.label
    assets = release.assets
    if not assets:
        raise DoomDeckError(f"GitHub release {repo}@{tag_name} has no downloadable assets")

    ranked = sorted(assets, key=scorer, reverse=True)
    chosen = ranked[0]
    if scorer(chosen) < minimum_score:
        names = ", ".join(asset.name for asset in assets)
        raise DoomDeckError(f"Could not identify a suitable {error_label} for {repo}@{tag_name}. Assets: {names}")
    return ReleaseAsset(
        name=chosen.name,
        url=chosen.browser_download_url,
        size=chosen.size,
        tag_name=str(tag_name),
        sha256=chosen.digest.removeprefix("sha256:") if chosen.digest else None,
    )


def _repo_key(repo: str) -> str:
    return repo.split("/")[-1].lower().replace("_", "").replace("-", "")


def _linux_appimage_score(repo: str, prefer_legacy_appimage: bool) -> Callable[[GitHubReleaseAssetPayload], int]:
    repo_key = _repo_key(repo)

    def score(asset: GitHubReleaseAssetPayload) -> int:
        lower = asset.name.lower()
        value = 0
        if "appimage" in lower:
            value += 100
        if "linux" in lower:
            value += 50
        if any(token in lower for token in ["x86_64", "x64", "amd64"]):
            value += 30
        if repo_key in lower.replace("_", "").replace("-", ""):
            value += 10
        if "legacy" in lower:
            value += 20 if prefer_legacy_appimage else -25
        if any(token in lower for token in ["windows", "win64", ".exe", "mac", "dmg", "arm64", "aarch64"]):
            value -= 100
        return value

    return score


def _windows_zip_score(repo: str) -> Callable[[GitHubReleaseAssetPayload], int]:
    repo_key = _repo_key(repo)

    def score(asset: GitHubReleaseAssetPayload) -> int:
        lower = asset.name.lower()
        compact = lower.replace("_", "").replace("-", "")
        value = 0
        if lower.endswith(".zip"):
            value += 100
        if "windows" in lower or "win64" in lower:
            value += 80
        if any(token in lower for token in ["x86_64", "x64", "amd64"]):
            value += 40
        if "recent" in lower:
            value += 15
        if repo_key in compact:
            value += 10
        if any(token in lower for token in ["legacy", "i386", "i686", "x86-32"]):
            value -= 80
        if any(token in lower for token in ["linux", "appimage", "mac", "dmg", "arm64", "aarch64"]):
            value -= 120
        return value

    return score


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
