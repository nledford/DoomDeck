"""How an install provides Brutal Doom and Project Brutality: a local file, an existing install, or a download."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
from fakes import (
    FakeClock,
    FakeDownloader,
    FakeModDBSource,
    FakeReleaseSource,
    dry_run_workspace,
    file_workspace,
)

from doomdeck.application.mod_resolution import (
    ModRequest,
    UpstreamSources,
    resolve_managed_mod,
)
from doomdeck.domain.downloads import ModDBDownload, ReleaseAsset
from doomdeck.domain.models import Dirs, DoomDeckError
from doomdeck.domain.mods import BRUTAL_DOOM_MOD, PROJECT_BRUTALITY_MOD, ManagedMod
from doomdeck.domain.paths import build_dirs

LOGGER = logging.getLogger("test.mod_resolution")
BRUTAL_PAYLOAD = b"brutal doom pk3"
PB_PAYLOAD = b"project brutality wad"
MODDB_PAGE = "https://www.moddb.com/mods/brutal-doom/downloads/brutal-doom-v22"
MODDB_MIRROR = "https://www.moddb.com/downloads/mirror/123"
PB_URL = "https://github.com/pa1nki113r/Project_Brutality/releases/download/v3/PB.wad"


class RecordingDownloader(FakeDownloader):
    """Keep the request headers and the limits of every download."""

    def __init__(self, payloads: dict[str, bytes] | None = None, *, dry_run: bool = False) -> None:
        super().__init__(payloads, dry_run=dry_run)
        self.requests: list[dict[str, Any]] = []

    def download(self, url: str, dest: Path, *, force: bool = False, headers: dict[str, str] | None = None,
                 allowed_hosts: Iterable[str] | None = None, **kwargs: Any) -> Path:
        self.requests.append({"force": force, "headers": headers, "allowed_hosts": allowed_hosts, **kwargs})
        return super().download(url, dest, force=force, headers=headers, allowed_hosts=allowed_hosts, **kwargs)


def md5(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def moddb_download(payload: bytes = BRUTAL_PAYLOAD, *, updated: str = "2026-01-01", md5_value: str | None = None) -> ModDBDownload:
    return ModDBDownload(
        title="Brutal Doom v22",
        page_url=MODDB_PAGE,
        filename="brutalv22.pk3",
        download_url=MODDB_MIRROR,
        updated=updated,
        md5=md5(payload) if md5_value is None else md5_value,
    )


def pb_asset(payload: bytes = PB_PAYLOAD, *, name: str = "PB.wad", url: str = PB_URL, size: int | None = None,
             sha256: str | None = None) -> ReleaseAsset:
    return ReleaseAsset(
        name=name,
        url=url,
        size=len(payload) if size is None else size,
        tag_name="v3",
        sha256=hashlib.sha256(payload).hexdigest() if sha256 is None else sha256,
    )


@pytest.fixture
def dirs(tmp_path: Path) -> Dirs:
    return build_dirs(tmp_path / "Doom")


def resolve(
    mod: ManagedMod,
    request: ModRequest,
    dirs: Dirs,
    *,
    downloader: FakeDownloader | None = None,
    moddb: FakeModDBSource | None = None,
    releases: FakeReleaseSource | None = None,
) -> Path | None:
    sources = UpstreamSources(
        downloader=downloader or FakeDownloader(),
        releases=releases or FakeReleaseSource(),
        moddb=moddb or FakeModDBSource(),
    )
    workspace = dry_run_workspace(dirs.backups) if request.dry_run else file_workspace(dirs.backups)
    return resolve_managed_mod(mod, request, dirs, workspace, LOGGER, clock=FakeClock(), sources=sources)


def metadata(path: Path) -> dict[str, str]:
    data: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
    return data


def brutal_alias(dirs: Dirs) -> Path:
    return dirs.brutal / "brutal-doom.pk3"


def pb_alias(dirs: Dirs) -> Path:
    return dirs.project_brutality / "project-brutality.pk3"


def install_brutal_from_moddb(dirs: Dirs, selected: ModDBDownload, payload: bytes = BRUTAL_PAYLOAD) -> Path | None:
    return resolve(
        BRUTAL_DOOM_MOD, ModRequest(), dirs,
        downloader=FakeDownloader({selected.download_url: payload}),
        moddb=FakeModDBSource(brutal_doom={"latest": selected}),
    )


@pytest.mark.parametrize(("mod", "option"), [(BRUTAL_DOOM_MOD, "--brutal-doom-file"), (PROJECT_BRUTALITY_MOD, "--project-brutality-file")])
def test_a_missing_local_file_names_its_option(dirs: Dirs, tmp_path: Path, mod: ManagedMod, option: str) -> None:
    with pytest.raises(DoomDeckError) as raised:
        resolve(mod, ModRequest(file=tmp_path / "missing.pk3"), dirs)

    assert str(raised.value) == f"{option} does not exist: {tmp_path / 'missing.pk3'}"


@pytest.mark.parametrize("mod", [BRUTAL_DOOM_MOD, PROJECT_BRUTALITY_MOD])
def test_a_local_file_must_be_a_mod_archive(dirs: Dirs, tmp_path: Path, mod: ManagedMod) -> None:
    src = tmp_path / "notes.txt"
    src.write_text("not a mod\n", encoding="utf-8")

    with pytest.raises(DoomDeckError) as raised:
        resolve(mod, ModRequest(file=src), dirs)

    assert str(raised.value) == f"{mod.name} file should be a .pk3/.wad/.zip, got: {src}"


def test_a_local_file_is_installed_again_even_when_current(dirs: Dirs, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    src = tmp_path / "Brutal.PK3"
    src.write_bytes(BRUTAL_PAYLOAD)
    resolve(BRUTAL_DOOM_MOD, ModRequest(file=src), dirs)

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        result = resolve(BRUTAL_DOOM_MOD, ModRequest(file=src), dirs)

    assert result == brutal_alias(dirs)
    assert brutal_alias(dirs).read_bytes() == BRUTAL_PAYLOAD
    assert caplog.messages == [f"Install Brutal Doom archive: {src} -> {brutal_alias(dirs)}"]
    recorded = metadata(dirs.brutal / "brutal-doom.json")
    assert (recorded["source_type"], recorded["source_path"]) == ("local_file", str(src))


def test_a_project_brutality_file_installs_as_its_alias(dirs: Dirs, tmp_path: Path) -> None:
    src = tmp_path / "pb.wad"
    src.write_bytes(PB_PAYLOAD)

    assert resolve(PROJECT_BRUTALITY_MOD, ModRequest(file=src), dirs) == pb_alias(dirs)
    assert pb_alias(dirs).read_bytes() == PB_PAYLOAD
    assert metadata(dirs.project_brutality / "project-brutality.json")["source_type"] == "local_file"


@pytest.mark.parametrize(("mod", "action"), [(BRUTAL_DOOM_MOD, "update"), (PROJECT_BRUTALITY_MOD, "download")])
def test_skipping_a_mod_keeps_an_existing_install(dirs: Dirs, caplog: pytest.LogCaptureFixture, mod: ManagedMod, action: str) -> None:
    alias = mod.alias_path(dirs.brutal if mod is BRUTAL_DOOM_MOD else dirs.project_brutality)
    alias.parent.mkdir(parents=True)
    alias.write_bytes(b"existing")

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        assert resolve(mod, ModRequest(skip=True, url="https://example.test/new.pk3"), dirs) == alias

    assert caplog.messages == [f"Skipping {mod.name} {action}; using existing {alias}"]
    assert alias.read_bytes() == b"existing"


@pytest.mark.parametrize(("mod", "action"), [(BRUTAL_DOOM_MOD, "update"), (PROJECT_BRUTALITY_MOD, "download")])
def test_skipping_a_mod_without_an_install(dirs: Dirs, caplog: pytest.LogCaptureFixture, mod: ManagedMod, action: str) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        assert resolve(mod, ModRequest(skip=True), dirs) is None

    assert caplog.messages == [f"Skipping {mod.name} {action}"]


def test_skipping_downloads_uses_an_existing_install(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    alias = pb_alias(dirs)
    alias.parent.mkdir(parents=True)
    alias.write_bytes(b"existing")

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        assert resolve(PROJECT_BRUTALITY_MOD, ModRequest(skip_downloads=True), dirs) == alias

    assert caplog.messages == [f"Skipping downloads; using existing Project Brutality file {alias}"]


def test_skipping_downloads_without_project_brutality_installed(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    dirs.project_brutality.mkdir(parents=True)
    (dirs.project_brutality / "pb-old.pk3").write_bytes(PB_PAYLOAD)

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        assert resolve(PROJECT_BRUTALITY_MOD, ModRequest(skip_downloads=True), dirs) is None

    assert caplog.messages == [f"Skipping downloads and Project Brutality is not installed: {pb_alias(dirs)}"]
    assert not pb_alias(dirs).exists()


def write_candidate(directory: Path, name: str, payload: bytes, mtime: float) -> Path:
    path = directory / name
    path.write_bytes(payload)
    os.utime(path, (mtime, mtime))
    return path


def test_skipping_downloads_aliases_the_best_existing_brutal_doom_file(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    dirs.brutal.mkdir(parents=True)
    write_candidate(dirs.brutal, "newer-other.pk3", b"other", 300.0)
    write_candidate(dirs.brutal, "notes.txt", b"notes", 400.0)
    (dirs.brutal / "folder.pk3").mkdir()
    write_candidate(dirs.brutal, "brutalv20.pk3", b"old brutal", 100.0)
    best = write_candidate(dirs.brutal, "BrutalV21.ZIP", b"new brutal", 200.0)
    best.write_bytes(_zip_with_member("brutalv21.pk3", b"new brutal"))
    os.utime(best, (200.0, 200.0))

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        result = resolve(BRUTAL_DOOM_MOD, ModRequest(skip_downloads=True), dirs)

    assert result == brutal_alias(dirs)
    assert brutal_alias(dirs).read_bytes() == b"new brutal"
    recorded = metadata(dirs.brutal / "brutal-doom.json")
    assert (recorded["source_type"], recorded["source_path"]) == ("local_existing", str(best))
    assert caplog.messages[-1] == f"Skipping downloads; aliased existing Brutal Doom file {brutal_alias(dirs)}"


def test_skipping_downloads_aliases_the_newest_file_when_none_is_named_brutal(dirs: Dirs) -> None:
    dirs.brutal.mkdir(parents=True)
    write_candidate(dirs.brutal, "older.wad", b"older", 100.0)
    write_candidate(dirs.brutal, "newer.pk3", b"newer", 200.0)

    assert resolve(BRUTAL_DOOM_MOD, ModRequest(skip_downloads=True), dirs) == brutal_alias(dirs)
    assert brutal_alias(dirs).read_bytes() == b"newer"


def test_skipping_downloads_without_any_brutal_doom_file(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    dirs.brutal.mkdir(parents=True)
    (dirs.brutal / "readme.txt").write_text("", encoding="utf-8")

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        assert resolve(BRUTAL_DOOM_MOD, ModRequest(skip_downloads=True), dirs) is None

    assert caplog.messages == [f"Skipping downloads and Brutal Doom is not installed: {brutal_alias(dirs)}"]


def _zip_with_member(name: str, data: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, data)
    return buffer.getvalue()


def test_an_explicit_brutal_doom_url_downloads_into_the_downloads_folder(dirs: Dirs) -> None:
    url = "https://example.test/files/Brutal%20v22.pk3?mirror=1"
    downloader = FakeDownloader({url: BRUTAL_PAYLOAD})

    assert resolve(BRUTAL_DOOM_MOD, ModRequest(url=url), dirs, downloader=downloader) == brutal_alias(dirs)

    assert downloader.calls == [(url, dirs.downloads / "Brutal-20v22.pk3")]
    recorded = metadata(dirs.brutal / "brutal-doom.json")
    assert {key: recorded[key] for key in ("source_type", "source_url", "source_filename")} == {
        "source_type": "explicit_url",
        "source_url": url,
        "source_filename": "Brutal-20v22.pk3",
    }


@pytest.mark.parametrize(("mod", "fallback"), [(BRUTAL_DOOM_MOD, "brutal-doom.zip"), (PROJECT_BRUTALITY_MOD, "Project_Brutality.zip")])
def test_an_explicit_url_without_a_usable_name_uses_the_fallback_name(dirs: Dirs, mod: ManagedMod, fallback: str) -> None:
    url = "https://example.test/get/@@@"
    downloader = FakeDownloader({url: _zip_with_member("mod.pk3", b"data")})

    resolve(mod, ModRequest(url=url), dirs, downloader=downloader)

    assert downloader.calls == [(url, dirs.downloads / fallback)]


def test_an_explicit_project_brutality_url_is_recorded_as_an_explicit_github_source(dirs: Dirs) -> None:
    url = "https://example.test/pb.wad"

    assert resolve(PROJECT_BRUTALITY_MOD, ModRequest(url=url), dirs, downloader=FakeDownloader({url: PB_PAYLOAD})) == pb_alias(dirs)

    recorded = metadata(dirs.project_brutality / "project-brutality.json")
    assert {key: recorded[key] for key in ("source_type", "source_url", "source_tag")} == {
        "source_type": "github",
        "source_url": url,
        "source_tag": "explicit-url",
    }


def test_an_explicit_url_reuses_a_finished_download_unless_forced(dirs: Dirs) -> None:
    url = "https://example.test/brutal.pk3"
    dirs.downloads.mkdir(parents=True)
    (dirs.downloads / "brutal.pk3").write_bytes(b"earlier download")
    downloader = FakeDownloader({url: BRUTAL_PAYLOAD})

    resolve(BRUTAL_DOOM_MOD, ModRequest(url=url), dirs, downloader=downloader)
    assert brutal_alias(dirs).read_bytes() == b"earlier download"

    resolve(BRUTAL_DOOM_MOD, ModRequest(url=url, force_download=True), dirs, downloader=downloader)
    assert brutal_alias(dirs).read_bytes() == BRUTAL_PAYLOAD


def test_an_explicit_url_reinstalls_a_current_install_only_when_forced(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    url = "https://example.test/brutal.pk3"
    downloader = FakeDownloader({url: BRUTAL_PAYLOAD})
    resolve(BRUTAL_DOOM_MOD, ModRequest(url=url), dirs, downloader=downloader)

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        resolve(BRUTAL_DOOM_MOD, ModRequest(url=url), dirs, downloader=downloader)
        assert caplog.messages == [f"Brutal Doom already current: {brutal_alias(dirs)}"]
        caplog.clear()
        resolve(BRUTAL_DOOM_MOD, ModRequest(url=url, force_download=True), dirs, downloader=downloader)

    assert caplog.messages == [f"Install Brutal Doom archive: {dirs.downloads / 'brutal.pk3'} -> {brutal_alias(dirs)}"]


def test_brutal_doom_installs_from_the_moddb_channel_with_its_page_as_referer(dirs: Dirs) -> None:
    selected = moddb_download()
    downloader = RecordingDownloader({MODDB_MIRROR: BRUTAL_PAYLOAD})

    result = resolve(
        BRUTAL_DOOM_MOD, ModRequest(channel="stable"), dirs,
        downloader=downloader, moddb=FakeModDBSource(brutal_doom={"stable": selected}),
    )

    assert result == brutal_alias(dirs)
    assert brutal_alias(dirs).read_bytes() == BRUTAL_PAYLOAD
    assert downloader.calls == [(MODDB_MIRROR, dirs.downloads / "brutalv22.pk3")]
    [request] = downloader.requests
    assert request["headers"] == {"Referer": MODDB_PAGE}
    assert request["force"] is True
    recorded = metadata(dirs.brutal / "brutal-doom.json")
    assert {key: value for key, value in recorded.items() if key.startswith("source_") and key != "source_sha256"} == {
        "source_type": "moddb",
        "source_channel": "stable",
        "source_title": "Brutal Doom v22",
        "source_page_url": MODDB_PAGE,
        "source_filename": "brutalv22.pk3",
        "source_updated": "2026-01-01",
        "source_md5": md5(BRUTAL_PAYLOAD),
        "source_download_url": MODDB_MIRROR,
    }


def test_brutal_doom_from_moddb_rejects_a_download_with_the_wrong_md5(dirs: Dirs) -> None:
    with pytest.raises(DoomDeckError, match="expected md5"):
        install_brutal_from_moddb(dirs, moddb_download(md5_value=md5(b"other")))

    assert not brutal_alias(dirs).exists()


def test_brutal_doom_from_moddb_installs_without_an_md5(dirs: Dirs) -> None:
    assert install_brutal_from_moddb(dirs, moddb_download(md5_value="")) == brutal_alias(dirs)
    assert brutal_alias(dirs).read_bytes() == BRUTAL_PAYLOAD


def test_brutal_doom_from_moddb_only_downloads_from_moddb_hosts(dirs: Dirs) -> None:
    selected = moddb_download()
    elsewhere = ModDBDownload(selected.title, selected.page_url, selected.filename, "https://example.test/brutal.pk3", selected.updated, selected.md5)

    with pytest.raises(DoomDeckError, match="host is not allowed"):
        install_brutal_from_moddb(dirs, elsewhere)


def test_brutal_doom_from_moddb_is_not_downloaded_again_when_current(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    selected = moddb_download()
    install_brutal_from_moddb(dirs, selected)
    downloader = FakeDownloader({MODDB_MIRROR: b"changed"})

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        result = resolve(BRUTAL_DOOM_MOD, ModRequest(), dirs, downloader=downloader, moddb=FakeModDBSource(brutal_doom={"latest": selected}))

    assert result == brutal_alias(dirs)
    assert downloader.calls == []
    assert caplog.messages == [f"Brutal Doom already current from ModDB: {brutal_alias(dirs)}"]


@pytest.mark.parametrize(
    ("changed", "metadata_key", "value"),
    [
        ({"channel": "stable"}, "source_channel", "stable"),
        ({"page_url": MODDB_PAGE + "-new"}, "source_page_url", MODDB_PAGE + "-new"),
        ({"filename": "brutalv23.pk3"}, "source_filename", "brutalv23.pk3"),
        ({"updated": "2026-02-02"}, "source_updated", "2026-02-02"),
    ],
)
def test_brutal_doom_from_moddb_updates_when_the_selected_file_changes(
    dirs: Dirs, caplog: pytest.LogCaptureFixture, changed: dict[str, str], metadata_key: str, value: str
) -> None:
    install_brutal_from_moddb(dirs, moddb_download())
    channel = changed.get("channel", "latest")
    original = moddb_download()
    selected = ModDBDownload(
        original.title,
        changed.get("page_url", original.page_url),
        changed.get("filename", original.filename),
        original.download_url,
        changed.get("updated", original.updated),
        original.md5,
    )
    downloader = FakeDownloader({MODDB_MIRROR: BRUTAL_PAYLOAD})

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        result = resolve(
            BRUTAL_DOOM_MOD, ModRequest(channel=channel), dirs,
            downloader=downloader, moddb=FakeModDBSource(brutal_doom={channel: selected}),
        )

    assert result == brutal_alias(dirs)
    assert downloader.calls == [(MODDB_MIRROR, dirs.downloads / selected.filename)]
    assert metadata(dirs.brutal / "brutal-doom.json")[metadata_key] == value
    # The same payload is installed again rather than only having its metadata refreshed.
    assert caplog.messages == [f"Install Brutal Doom archive: {dirs.downloads / selected.filename} -> {brutal_alias(dirs)}"]


def test_brutal_doom_from_moddb_replaces_an_install_recorded_from_another_source(dirs: Dirs) -> None:
    selected = moddb_download()
    install_brutal_from_moddb(dirs, selected)
    # Installing the same file from an explicit URL keeps the ModDB fields and records the new source type.
    url = "https://example.test/brutalv22.pk3"
    resolve(BRUTAL_DOOM_MOD, ModRequest(url=url), dirs, downloader=FakeDownloader({url: BRUTAL_PAYLOAD}))
    assert metadata(dirs.brutal / "brutal-doom.json")["source_type"] == "explicit_url"
    downloader = FakeDownloader({MODDB_MIRROR: BRUTAL_PAYLOAD})

    resolve(BRUTAL_DOOM_MOD, ModRequest(), dirs, downloader=downloader, moddb=FakeModDBSource(brutal_doom={"latest": selected}))

    assert downloader.calls == [(MODDB_MIRROR, dirs.downloads / "brutalv22.pk3")]
    assert metadata(dirs.brutal / "brutal-doom.json")["source_type"] == "moddb"


def test_brutal_doom_from_moddb_updates_when_the_md5_changes(dirs: Dirs) -> None:
    install_brutal_from_moddb(dirs, moddb_download())
    payload = b"updated payload"
    (dirs.downloads / "brutalv22.pk3").write_bytes(b"stale")

    assert install_brutal_from_moddb(dirs, moddb_download(payload), payload) == brutal_alias(dirs)
    assert brutal_alias(dirs).read_bytes() == payload


def test_brutal_doom_from_moddb_reinstalls_a_changed_install(dirs: Dirs) -> None:
    install_brutal_from_moddb(dirs, moddb_download())
    brutal_alias(dirs).write_bytes(b"edited by hand")

    install_brutal_from_moddb(dirs, moddb_download())

    assert brutal_alias(dirs).read_bytes() == BRUTAL_PAYLOAD


def test_brutal_doom_from_moddb_without_metadata_installs_again(dirs: Dirs) -> None:
    install_brutal_from_moddb(dirs, moddb_download())
    (dirs.brutal / "brutal-doom.json").unlink()
    brutal_alias(dirs).write_bytes(b"unknown")

    install_brutal_from_moddb(dirs, moddb_download())

    assert brutal_alias(dirs).read_bytes() == BRUTAL_PAYLOAD


def test_brutal_doom_from_moddb_force_downloads_a_current_install(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    selected = moddb_download()
    install_brutal_from_moddb(dirs, selected)
    downloader = RecordingDownloader({MODDB_MIRROR: BRUTAL_PAYLOAD})

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        resolve(BRUTAL_DOOM_MOD, ModRequest(force_download=True), dirs, downloader=downloader,
                moddb=FakeModDBSource(brutal_doom={"latest": selected}))

    assert [request["force"] for request in downloader.requests] == [True]
    assert caplog.messages == [f"Install Brutal Doom archive: {dirs.downloads / 'brutalv22.pk3'} -> {brutal_alias(dirs)}"]


def test_brutal_doom_keeps_an_existing_install_when_moddb_fails(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    alias = brutal_alias(dirs)
    alias.parent.mkdir(parents=True)
    alias.write_bytes(b"existing")

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        assert resolve(BRUTAL_DOOM_MOD, ModRequest(channel="stable"), dirs) == alias

    assert caplog.messages == [
        (
            "Could not check Brutal Doom updates automatically; using existing alias: "
            "Could not find a suitable Brutal Doom ModDB download for channel 'stable'"
        )
    ]


def test_brutal_doom_is_not_installed_when_moddb_fails(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        assert resolve(BRUTAL_DOOM_MOD, ModRequest(), dirs) is None

    assert caplog.messages == [
        "Could not install Brutal Doom automatically: Could not find a suitable Brutal Doom ModDB download for channel 'latest'"
    ]


def test_project_brutality_installs_the_latest_github_release(dirs: Dirs) -> None:
    downloader = RecordingDownloader({PB_URL: PB_PAYLOAD})

    result = resolve(PROJECT_BRUTALITY_MOD, ModRequest(), dirs, downloader=downloader, releases=FakeReleaseSource(project_brutality=pb_asset()))

    assert result == pb_alias(dirs)
    assert pb_alias(dirs).read_bytes() == PB_PAYLOAD
    assert downloader.calls == [(PB_URL, dirs.downloads / "PB.wad")]
    assert [request["force"] for request in downloader.requests] == [False]
    recorded = metadata(dirs.project_brutality / "project-brutality.json")
    assert {key: recorded[key] for key in ("source_type", "source_url", "source_tag")} == {
        "source_type": "github",
        "source_url": PB_URL,
        "source_tag": "v3",
    }


def test_project_brutality_asks_for_the_project_repository(dirs: Dirs) -> None:
    class RepoReleases(FakeReleaseSource):
        def project_brutality_asset(self, repo: str) -> ReleaseAsset:
            raise DoomDeckError(f"release lookup for {repo}")

    with pytest.raises(DoomDeckError) as raised:
        resolve(PROJECT_BRUTALITY_MOD, ModRequest(), dirs, releases=RepoReleases())

    assert str(raised.value) == "release lookup for pa1nki113r/Project_Brutality"


def test_project_brutality_uses_the_fallback_name_for_an_unusable_asset_name(dirs: Dirs) -> None:
    downloader = FakeDownloader({PB_URL: PB_PAYLOAD})

    resolve(PROJECT_BRUTALITY_MOD, ModRequest(), dirs, downloader=downloader, releases=FakeReleaseSource(project_brutality=pb_asset(name="@@@")))

    assert downloader.calls == [(PB_URL, dirs.downloads / "Project_Brutality.zip")]


@pytest.mark.parametrize(
    ("asset", "message"),
    [
        (pb_asset(size=len(PB_PAYLOAD) + 1), "size"),
        (pb_asset(sha256="0" * 64), "expected sha256"),
        (pb_asset(url="https://example.test/PB.wad"), "host is not allowed"),
    ],
)
def test_project_brutality_rejects_a_download_that_does_not_match_the_release(dirs: Dirs, asset: ReleaseAsset, message: str) -> None:
    downloader = FakeDownloader({asset.url: PB_PAYLOAD})

    with pytest.raises(DoomDeckError, match=message):
        resolve(PROJECT_BRUTALITY_MOD, ModRequest(), dirs, downloader=downloader, releases=FakeReleaseSource(project_brutality=asset))

    assert not pb_alias(dirs).exists()


def test_project_brutality_downloads_again_only_when_forced(dirs: Dirs, caplog: pytest.LogCaptureFixture) -> None:
    releases = FakeReleaseSource(project_brutality=pb_asset())
    downloader = RecordingDownloader({PB_URL: PB_PAYLOAD})
    resolve(PROJECT_BRUTALITY_MOD, ModRequest(), dirs, downloader=downloader, releases=releases)

    with caplog.at_level(logging.INFO, logger=LOGGER.name):
        resolve(PROJECT_BRUTALITY_MOD, ModRequest(), dirs, downloader=downloader, releases=releases)
        assert caplog.messages == [f"Project Brutality already current: {pb_alias(dirs)}"]
        caplog.clear()
        resolve(PROJECT_BRUTALITY_MOD, ModRequest(force_download=True), dirs, downloader=downloader, releases=releases)

    assert [request["force"] for request in downloader.requests] == [False, False, True]
    assert caplog.messages == [f"Install Project Brutality archive: {dirs.downloads / 'PB.wad'} -> {pb_alias(dirs)}"]


def test_a_dry_run_resolves_the_alias_without_writing(dirs: Dirs) -> None:
    downloader = FakeDownloader(dry_run=True)

    result = resolve(PROJECT_BRUTALITY_MOD, ModRequest(dry_run=True), dirs, downloader=downloader, releases=FakeReleaseSource(project_brutality=pb_asset()))

    assert result == pb_alias(dirs)
    assert not dirs.root.exists()
