"""Parse saved ModDB pages and GitHub release JSON from tests/fixtures/.

The fixtures are small synthetic pages in the shape the upstream sites serve. When
an upstream page changes shape, update the fixture so the parser change shows up
as a fixture diff in the pull request.
"""
from __future__ import annotations

import json
import logging
import urllib.error
from pathlib import Path
from unittest.mock import patch

from doomdeck.domain.downloads import ModDBDownload, ReleaseAsset
from doomdeck.domain.mods import BRUTAL_DOOM_MODDB_URL
from doomdeck.infrastructure.github_api import validate_github_release_payload
from doomdeck.infrastructure.github_releases import (
    select_linux_appimage_release_asset,
    select_windows_zip_release_asset,
)
from doomdeck.infrastructure.moddb import (
    BRUTAL_DOOM_DOWNLOADS_URL,
    select_brutal_doom_download,
    select_moddb_wad_download,
)

FIXTURES = Path(__file__).parent / "fixtures"
LOGGER = logging.getLogger("test")


def _serve_moddb_pages(pages: dict[str, str]):
    def fetch(url: str, _logger: logging.Logger, *, user_agent: str) -> str:
        if url not in pages:
            raise urllib.error.URLError(f"no fixture for {url}")
        return (FIXTURES / "moddb" / pages[url]).read_text(encoding="utf-8")

    return patch("doomdeck.infrastructure.moddb.fetch_text_url", side_effect=fetch)


def test_brutal_doom_download_is_parsed_from_saved_moddb_pages() -> None:
    file_page = "https://www.moddb.com/mods/brutal-doom/downloads/brutal-doom-v21-full-version"
    pages = {
        BRUTAL_DOOM_MODDB_URL: "brutal-doom-downloads.html",
        BRUTAL_DOOM_DOWNLOADS_URL: "brutal-doom-downloads.html",
        file_page: "brutal-doom-v21-file-page.html",
        "https://www.moddb.com/downloads/start/100001": "download-start-page.html",
    }

    with _serve_moddb_pages(pages):
        selected = select_brutal_doom_download("stable", LOGGER, user_agent="test-agent")

    assert selected == ModDBDownload(
        title="Brutal Doom v21 Full Version",
        page_url=file_page,
        filename="brutalv21.zip",
        download_url=(
            "https://www.moddb.com/downloads/mirror/100001/130/0123456789abcdef0123456789abcdef/"
            "?referer=https%3A%2F%2Fwww.moddb.com%2F"
        ),
        updated="Mar 2nd, 2026",
        md5="0123456789abcdef0123456789abcdef",
    )


def test_moddb_wad_download_is_parsed_from_saved_addon_pages() -> None:
    page_url = "https://www.moddb.com/games/doom/addons/example-episode-v11"
    pages = {
        page_url: "wad-addon-page.html",
        "https://www.moddb.com/addons/start/200002": "addon-start-page.html",
    }

    with _serve_moddb_pages(pages):
        selected = select_moddb_wad_download(page_url, LOGGER, user_agent="test-agent")

    # The title is the first text line, which is the page's <title> element.
    assert selected == ModDBDownload(
        title="Example Episode v1.1 addon - Doom - ModDB",
        page_url=page_url,
        filename="example_episode_v11.zip",
        download_url="https://www.moddb.com/addons/mirror/200002/131/fedcba9876543210fedcba9876543210",
        updated="Jan 15th, 2026",
        md5="fedcba9876543210fedcba9876543210",
    )


def test_doomrunner_assets_are_selected_from_saved_github_release() -> None:
    payload = json.loads((FIXTURES / "github" / "doomrunner-release.json").read_text(encoding="utf-8"))
    release = validate_github_release_payload(payload, "Youda008/DoomRunner")
    download = "https://github.com/Youda008/DoomRunner/releases/download/v1.9.2/"

    assert select_windows_zip_release_asset(release, "Youda008/DoomRunner") == ReleaseAsset(
        name="DoomRunner-1.9.2-Windows-recent_x86_64.zip",
        url=download + "DoomRunner-1.9.2-Windows-recent_x86_64.zip",
        size=15728640,
        tag_name="v1.9.2",
        sha256="3" * 64,
    )
    assert select_linux_appimage_release_asset(release, "Youda008/DoomRunner", prefer_legacy_appimage=False) == ReleaseAsset(
        name="DoomRunner-1.9.2-Linux-x86_64.AppImage",
        url=download + "DoomRunner-1.9.2-Linux-x86_64.AppImage",
        size=31457280,
        tag_name="v1.9.2",
        sha256="1" * 64,
    )
    assert select_linux_appimage_release_asset(release, "Youda008/DoomRunner", prefer_legacy_appimage=True).name == (
        "DoomRunner-1.9.2-Linux-legacy_x86_64.AppImage"
    )
