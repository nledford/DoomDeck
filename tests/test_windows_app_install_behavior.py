"""Installing the Windows Doom Runner and UZDoom builds from GitHub releases or a supplied URL."""
from __future__ import annotations

import hashlib
import io
import logging
import zipfile
from pathlib import Path

import pytest
from fakes import (
    FIXED_NOW,
    FakeClock,
    FakeDownloader,
    FakeReleaseSource,
    file_workspace,
)

from doomdeck.application.windows_apps import install_windows_app_from_github
from doomdeck.domain.downloads import ReleaseAsset
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.timestamps import unique_stamp

LOGGER_NAME = "doomdeck.test.windows_apps"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.windows_apps.workspace")
REPO = "Youda008/DoomRunner"
RELEASE_URL = "https://github.com/Youda008/DoomRunner/releases/download/v1/DoomRunner.zip"


def app_zip(content: bytes = b"doomrunner", exe: str = "DoomRunner.exe", extra: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(exe, content)
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


def release(
    payload: bytes, *, name: str = "DoomRunner.zip", url: str = RELEASE_URL, size: int | None = None, sha256: str | None = ""
) -> FakeReleaseSource:
    digest = hashlib.sha256(payload).hexdigest() if sha256 == "" else sha256
    return FakeReleaseSource(windows={REPO: ReleaseAsset(name, url, len(payload) if size is None else size, "v1", digest)})


def install(
    tmp_path: Path,
    *,
    releases: FakeReleaseSource | None = None,
    downloader: FakeDownloader | None = None,
    explicit_url: str | None = None,
    skip_downloads: bool = False,
    user_files: tuple[str, ...] = (),
) -> Path | None:
    return install_windows_app_from_github(
        REPO,
        tmp_path / "Doom" / "tools" / "doomrunner",
        "DoomRunner.exe",
        explicit_url=explicit_url,
        downloads_dir=tmp_path / "Doom" / "downloads",
        skip_downloads=skip_downloads,
        force_download=False,
        releases=releases or FakeReleaseSource(),
        downloader=downloader or FakeDownloader(),
        workspace=file_workspace(tmp_path / "Doom" / "backups", WORKSPACE_LOGGER),
        logger=LOGGER,
        clock=FakeClock(),
        user_files=user_files,
    )


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def test_skipped_download_reuses_an_installed_app(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    exe = tmp_path / "Doom" / "tools" / "doomrunner" / "DoomRunner.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"installed")

    with caplog.at_level(logging.INFO):
        assert install(tmp_path, skip_downloads=True) == exe

    assert use_case_messages(caplog) == [f"Skipping download; using existing Windows app {exe}"]


def test_skipped_download_without_an_installed_app_warns(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        assert install(tmp_path, skip_downloads=True) is None

    exe = tmp_path / "Doom" / "tools" / "doomrunner" / "DoomRunner.exe"
    assert use_case_messages(caplog) == [f"Skipping download and target does not exist: {exe}"]


@pytest.mark.parametrize(
    ("url", "saved_as"),
    [("https://example.com/?build=1", "DoomRunner.zip"), ("https://example.com/builds/dr-1.9.zip?x=1", "dr-1.9.zip")],
)
def test_explicit_download_is_saved_under_its_own_or_the_repository_name(tmp_path: Path, url: str, saved_as: str) -> None:
    install(tmp_path, downloader=FakeDownloader({url: app_zip(b"custom")}), explicit_url=url)

    assert (tmp_path / "Doom" / "downloads" / saved_as).is_file()
    assert (tmp_path / "Doom" / "tools" / "doomrunner" / "DoomRunner.exe").read_bytes() == b"custom"


def test_release_with_an_unusable_asset_name_is_saved_under_the_repository_name(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    payload = app_zip()

    with caplog.at_level(logging.INFO):
        install(tmp_path, releases=release(payload, name="..."), downloader=FakeDownloader({RELEASE_URL: payload}))

    archive = tmp_path / "Doom" / "downloads" / "DoomRunner.zip"
    temp_dir = tmp_path / "Doom" / "tools" / f".doomrunner.extract-{unique_stamp(FIXED_NOW)}"
    assert archive.is_file()
    assert use_case_messages(caplog) == [f"Extract Windows app archive: {archive} -> {temp_dir}"]


def test_release_without_a_digest_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(DoomDeckError) as raised:
        install(tmp_path, releases=release(app_zip(), sha256=None))

    assert str(raised.value) == f"GitHub release asset for {REPO} did not include a SHA-256 digest: DoomRunner.zip"


@pytest.mark.parametrize(
    ("asset", "message"),
    [
        ({"size": 1}, "size mismatch"),
        ({"sha256": "0" * 64}, "checksum mismatch"),
        ({"url": "https://example.com/DoomRunner.zip"}, "example.com"),
    ],
)
def test_release_download_is_checked_against_the_release(tmp_path: Path, asset: dict, message: str) -> None:
    payload = app_zip()
    url = asset.get("url", RELEASE_URL)

    with pytest.raises(DoomDeckError, match=message):
        install(tmp_path, releases=release(payload, **asset), downloader=FakeDownloader({url: payload}))

    assert not (tmp_path / "Doom" / "tools" / "doomrunner").exists()


def test_archive_without_the_executable_is_rejected_and_cleaned_up(tmp_path: Path) -> None:
    payload = app_zip(exe="Other.exe")

    with pytest.raises(DoomDeckError) as raised:
        install(tmp_path, releases=release(payload), downloader=FakeDownloader({RELEASE_URL: payload}))

    archive = tmp_path / "Doom" / "downloads" / "DoomRunner.zip"
    assert str(raised.value) == f"Windows archive did not contain expected executable DoomRunner.exe: {archive}"
    assert sorted(path.name for path in (tmp_path / "Doom" / "tools").iterdir()) == []


def test_leftover_extraction_folder_is_replaced(tmp_path: Path) -> None:
    payload = app_zip()
    leftover = tmp_path / "Doom" / "tools" / f".doomrunner.extract-{unique_stamp(FIXED_NOW)}"
    leftover.mkdir(parents=True)
    (leftover / "stale.txt").write_text("stale", encoding="utf-8")

    install(tmp_path, releases=release(payload), downloader=FakeDownloader({RELEASE_URL: payload}))

    assert sorted(path.name for path in (tmp_path / "Doom" / "tools" / "doomrunner").iterdir()) == ["DoomRunner.exe"]


def installed_app(tmp_path: Path, files: dict[str, bytes]) -> Path:
    target = tmp_path / "Doom" / "tools" / "doomrunner"
    target.mkdir(parents=True)
    for name, data in files.items():
        (target / name).write_bytes(data)
    return target


def backed_up_files(tmp_path: Path) -> dict[str, bytes]:
    backups = tmp_path / "Doom" / "backups"
    return {path.name: path.read_bytes() for path in backups.rglob("*") if path.is_file()}


def test_updating_an_app_keeps_its_user_files(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    target = installed_app(
        tmp_path, {"DoomRunner.exe": b"old", "old.dll": b"old library", "options.json": b'{"user": "settings"}'}
    )
    payload = app_zip(b"new")

    with caplog.at_level(logging.INFO):
        install(tmp_path, releases=release(payload), downloader=FakeDownloader({RELEASE_URL: payload}), user_files=("options.json",))

    assert f"Keep user file across the update: {target / 'options.json'}" in use_case_messages(caplog)
    assert {path.name: path.read_bytes() for path in target.iterdir()} == {
        "DoomRunner.exe": b"new",
        "options.json": b'{"user": "settings"}',
    }
    assert backed_up_files(tmp_path) == {
        "DoomRunner.exe": b"old",
        "old.dll": b"old library",
        "options.json": b'{"user": "settings"}',
    }


def test_a_user_file_wins_over_the_copy_in_the_new_release(tmp_path: Path) -> None:
    target = installed_app(tmp_path, {"DoomRunner.exe": b"old", "options.json": b"user"})
    payload = app_zip(b"new", extra={"options.json": b"release default"})

    install(tmp_path, releases=release(payload), downloader=FakeDownloader({RELEASE_URL: payload}), user_files=("options.json",))

    assert (target / "options.json").read_bytes() == b"user"


def test_a_release_default_is_installed_when_the_user_has_no_copy(tmp_path: Path) -> None:
    target = installed_app(tmp_path, {"DoomRunner.exe": b"old"})
    payload = app_zip(b"new", extra={"options.json": b"release default"})

    install(tmp_path, releases=release(payload), downloader=FakeDownloader({RELEASE_URL: payload}), user_files=("options.json",))

    assert (target / "options.json").read_bytes() == b"release default"


def test_files_not_named_as_user_files_are_replaced_with_the_release(tmp_path: Path) -> None:
    target = installed_app(tmp_path, {"DoomRunner.exe": b"old", "notes.txt": b"old notes"})
    payload = app_zip(b"new")

    install(tmp_path, releases=release(payload), downloader=FakeDownloader({RELEASE_URL: payload}), user_files=("options.json",))

    assert sorted(path.name for path in target.iterdir()) == ["DoomRunner.exe"]


def test_a_symlinked_user_file_stays_a_link_to_the_same_file(tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_bytes(b"outside")
    target = installed_app(tmp_path, {"DoomRunner.exe": b"old"})
    (target / "options.json").symlink_to(outside)
    payload = app_zip(b"new")

    install(tmp_path, releases=release(payload), downloader=FakeDownloader({RELEASE_URL: payload}), user_files=("options.json",))

    assert (target / "options.json").readlink() == outside
    assert outside.read_bytes() == b"outside"


def test_a_symlinked_user_file_replaces_the_copy_in_the_new_release(tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_bytes(b"outside")
    target = installed_app(tmp_path, {"DoomRunner.exe": b"old"})
    (target / "options.json").symlink_to(outside)
    payload = app_zip(b"new", extra={"options.json": b"release default"})

    install(tmp_path, releases=release(payload), downloader=FakeDownloader({RELEASE_URL: payload}), user_files=("options.json",))

    assert (target / "options.json").readlink() == outside
    assert outside.read_bytes() == b"outside"
