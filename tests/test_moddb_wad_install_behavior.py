"""Installing WAD payloads from ModDB pages, direct downloads, and archives into the PWAD folder."""
from __future__ import annotations

import hashlib
import logging
import zipfile
from pathlib import Path

import pytest
from fakes import (
    FIXED_NOW,
    FakeDownloader,
    FakeModDBSource,
    dry_run_workspace,
    file_workspace,
)

from doomdeck.application.moddb_wads import (
    install_moddb_wad_archive,
    install_moddb_wad_urls,
)
from doomdeck.domain.downloads import ModDBDownload
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.timestamps import second_stamp

LOGGER_NAME = "doomdeck.test.moddb_wads"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.moddb_wads.workspace")
PAGE_URL = "https://www.moddb.com/mods/example/downloads/example-wad"
DOWNLOAD_URL = "https://www.moddb.com/downloads/mirror/1/example.wad"


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def install(src: Path, pwads: Path, **options: bool) -> list[Path]:
    return install_moddb_wad_archive(src, pwads, file_workspace(pwads.parent / "backups", WORKSPACE_LOGGER), LOGGER, **options)


def write_zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return path


def test_direct_wad_download_is_installed_under_an_upper_case_name(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    src = tmp_path / "example.Wad"
    src.write_bytes(b"PWAD")
    pwads = tmp_path / "Doom" / "wads" / "pwads"

    with caplog.at_level(logging.INFO):
        installed = install(src, pwads)

    assert installed == [pwads / "EXAMPLE.WAD"]
    assert (pwads / "EXAMPLE.WAD").read_bytes() == b"PWAD"
    assert use_case_messages(caplog) == [f"Install ModDB WAD payload: example.Wad -> {pwads / 'EXAMPLE.WAD'}"]


def test_identical_payload_is_left_in_place(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    src = tmp_path / "example.wad"
    src.write_bytes(b"PWAD")
    pwads = tmp_path / "pwads"
    install(src, pwads)

    with caplog.at_level(logging.INFO):
        install(src, pwads)

    assert use_case_messages(caplog)[-1] == f"ModDB WAD payload already installed: {pwads / 'EXAMPLE.WAD'}"
    assert not (tmp_path / "backups").exists()


def test_changed_payload_replaces_the_installed_one_after_a_backup(tmp_path: Path) -> None:
    src = tmp_path / "example.wad"
    src.write_bytes(b"new")
    pwads = tmp_path / "pwads"
    pwads.mkdir()
    (pwads / "EXAMPLE.WAD").write_bytes(b"old")

    install(src, pwads)

    assert (pwads / "EXAMPLE.WAD").read_bytes() == b"new"
    backup = tmp_path / "backups" / f"EXAMPLE.WAD.{second_stamp(FIXED_NOW)}"
    assert backup.read_bytes() == b"old"


def test_install_replaces_a_temporary_file_left_by_an_interrupted_install(tmp_path: Path) -> None:
    src = tmp_path / "example.wad"
    src.write_bytes(b"PWAD")
    pwads = tmp_path / "pwads"
    pwads.mkdir()
    leftover = pwads / "EXAMPLE.WAD.tmp"
    leftover.write_bytes(b"partial")

    install(src, pwads)

    assert sorted(path.name for path in pwads.iterdir()) == ["EXAMPLE.WAD"]


def test_archive_payloads_are_named_without_the_shared_folder_and_other_files_are_skipped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    src = write_zip(tmp_path / "pack.zip", {"pack/readme.txt": b"docs", "pack/maps/map01.wad": b"one", "pack/extra.pk3": b"two"})
    pwads = tmp_path / "pwads"

    with caplog.at_level(logging.INFO):
        installed = install(src, pwads)

    assert installed == [pwads / "MAP01.WAD", pwads / "EXTRA.PK3"]
    assert use_case_messages(caplog) == [
        f"Install ModDB WAD payload: maps/map01.wad -> {pwads / 'MAP01.WAD'}",
        f"Install ModDB WAD payload: extra.pk3 -> {pwads / 'EXTRA.PK3'}",
    ]


def test_archive_without_a_payload_is_rejected(tmp_path: Path) -> None:
    src = write_zip(tmp_path / "pack.zip", {"readme.txt": b"docs"})

    with pytest.raises(DoomDeckError) as raised:
        install(src, tmp_path / "pwads")

    assert str(raised.value) == f"ModDB WAD archive has no .wad/.pk3 payload: {src}"


def test_download_of_another_file_type_is_rejected(tmp_path: Path) -> None:
    src = tmp_path / "example.txt"
    src.write_text("not a WAD", encoding="utf-8")

    with pytest.raises(DoomDeckError) as raised:
        install(src, tmp_path / "pwads")

    assert str(raised.value) == f"ModDB WAD file should be a .wad/.pk3/.zip, got: {src}"


def test_missing_download_is_reported_outside_a_dry_run(tmp_path: Path) -> None:
    src = tmp_path / "pack.zip"

    with pytest.raises(DoomDeckError) as raised:
        install(src, tmp_path / "pwads")

    assert str(raised.value) == f"ModDB WAD download is missing: {src}"


def test_dry_run_reports_archive_payloads_as_installed_after_the_download(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    src = tmp_path / "pack.zip"
    pwads = tmp_path / "pwads"

    with caplog.at_level(logging.INFO):
        installed = install_moddb_wad_archive(src, pwads, dry_run_workspace(tmp_path / "backups"), LOGGER, dry_run=True)

    assert installed == []
    assert use_case_messages(caplog) == [f"Install ModDB WAD archive payloads after download: {src} -> {pwads}"]


class HeaderRecordingDownloader(FakeDownloader):
    def __init__(self, payloads: dict[str, bytes]) -> None:
        super().__init__(payloads)
        self.headers: list[dict[str, str] | None] = []

    def download(self, url: str, dest: Path, *, headers: dict[str, str] | None = None, **options) -> Path:
        self.headers.append(headers)
        return super().download(url, dest, headers=headers, **options)


def moddb_source(md5: str) -> FakeModDBSource:
    return FakeModDBSource(
        wads={PAGE_URL: ModDBDownload("Example", PAGE_URL, "example.wad", DOWNLOAD_URL, "2026-01-01", md5)}
    )


def install_from_page(tmp_path: Path, downloader: FakeDownloader, *, md5: str = "", force_download: bool | None = None) -> list[Path]:
    options = {} if force_download is None else {"force_download": force_download}
    return install_moddb_wad_urls(
        [PAGE_URL],
        tmp_path / "downloads",
        tmp_path / "pwads",
        file_workspace(tmp_path / "backups", WORKSPACE_LOGGER),
        LOGGER,
        moddb=moddb_source(md5),
        downloader=downloader,
        dry_run=False,
        **options,
    )


def test_page_download_sends_the_page_as_referer_and_installs_the_file(tmp_path: Path) -> None:
    downloader = HeaderRecordingDownloader({DOWNLOAD_URL: b"PWAD"})

    installed = install_from_page(tmp_path, downloader, md5=hashlib.md5(b"PWAD", usedforsecurity=False).hexdigest())

    assert downloader.headers == [{"Referer": PAGE_URL}]
    assert installed == [tmp_path / "pwads" / "EXAMPLE.WAD"]
    assert installed[0].read_bytes() == b"PWAD"


def test_page_download_with_a_wrong_checksum_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(DoomDeckError, match="checksum mismatch.*expected md5 0{32}"):
        install_from_page(tmp_path, FakeDownloader({DOWNLOAD_URL: b"PWAD"}), md5="0" * 32)

    assert not (tmp_path / "pwads").exists()


@pytest.mark.parametrize(("force_download", "expected"), [(None, b"cached"), (True, b"fresh")])
def test_page_download_reuses_an_earlier_download_unless_forced(
    tmp_path: Path, force_download: bool | None, expected: bytes
) -> None:
    (tmp_path / "downloads").mkdir()
    (tmp_path / "downloads" / "example.wad").write_bytes(b"cached")

    (installed,) = install_from_page(tmp_path, FakeDownloader({DOWNLOAD_URL: b"fresh"}), force_download=force_download)

    assert installed.read_bytes() == expected
