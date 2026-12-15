"""`install-wads` runs: ModDB WAD downloads and the content groups they refresh."""
from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fakes import (
    FakeClock,
    FakeDownloader,
    FakeModDBSource,
    FakeReleaseSource,
    FakeSteamLibrary,
    file_workspace,
)

from doomdeck.application.install import run_install_wads
from doomdeck.application.launchers import write_launchers_and_manifest
from doomdeck.application.mod_resolution import UpstreamSources
from doomdeck.domain.downloads import ModDBDownload
from doomdeck.domain.models import Dirs, SteamInfo
from doomdeck.domain.paths import build_dirs

LOGGER_NAME = "doomdeck.test.install_wads_run"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.install_wads_run.workspace")


def page(name: str) -> tuple[str, ModDBDownload, str]:
    page_url = f"https://www.moddb.com/mods/{name}/downloads/{name}"
    download_url = f"https://www.moddb.com/downloads/mirror/{name}.wad"
    return page_url, ModDBDownload(name, page_url, f"{name}.wad", download_url, "2026-01-01", ""), download_url


def install_wads(dirs: Dirs, pages: list[str], downloader: FakeDownloader, *, force_download: bool = False) -> None:
    entries = [page(name) for name in pages]
    run_install_wads(
        dirs,
        [page_url for page_url, _download, _url in entries],
        file_workspace(dirs.backups, WORKSPACE_LOGGER),
        LOGGER,
        sources=UpstreamSources(
            downloader, FakeReleaseSource(), FakeModDBSource(wads={url: download for url, download, _ in entries})
        ),
        steam=SteamInfo(None, None, None, (), None),
        steam_library=FakeSteamLibrary(),
        dry_run=False,
        force_download=force_download,
        process_detector=lambda _programs: False,
    )


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def test_installed_payloads_are_listed(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    downloader = FakeDownloader({page(name)[2]: name.encode() for name in ("alpha", "beta")})

    with caplog.at_level(logging.INFO):
        install_wads(dirs, ["alpha", "beta"], downloader)

    assert f"Installed ModDB WAD payloads: {dirs.pwads / 'ALPHA.WAD'}, {dirs.pwads / 'BETA.WAD'}" in use_case_messages(caplog)


def test_no_pages_installs_nothing_and_says_so(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        install_wads(build_dirs(tmp_path / "Doom"), [], FakeDownloader())

    assert "No ModDB WAD payloads installed" in use_case_messages(caplog)


@pytest.mark.parametrize(("force_download", "expected"), [(False, b"cached"), (True, b"alpha")])
def test_earlier_downloads_are_reused_unless_forced(tmp_path: Path, force_download: bool, expected: bytes) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.downloads.mkdir(parents=True)
    (dirs.downloads / "alpha.wad").write_bytes(b"cached")

    install_wads(dirs, ["alpha"], FakeDownloader({page("alpha")[2]: b"alpha"}), force_download=force_download)

    assert (dirs.pwads / "ALPHA.WAD").read_bytes() == expected


def test_content_groups_keep_the_presets_of_an_existing_manifest(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    write_launchers_and_manifest(dirs, None, None, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER, clock=FakeClock())

    install_wads(dirs, [], FakeDownloader())

    assert '"preset:' in (dirs.doomrunner_config / "content-groups.json").read_text(encoding="utf-8")
