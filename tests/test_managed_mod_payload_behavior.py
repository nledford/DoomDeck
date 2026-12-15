"""Staging, reusing, and recording the Brutal Doom and Project Brutality payloads DoomDeck installs."""
from __future__ import annotations

import json
import logging
import os
import zipfile
from pathlib import Path

import pytest
from fakes import FakeClock, RecordingWorkspace, dry_run_workspace, file_workspace

from doomdeck.application.managed_mods import (
    install_brutal_doom_archive,
    install_project_brutality_archive,
    installed_payload_matches,
)
from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure.files import sha256_file

LOGGER_NAME = "doomdeck.test.managed_mods"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.managed_mods.workspace")
SOURCE = {"source_type": "local", "source_path": "/downloads/mod.zip"}
INSTALLERS = {"Brutal Doom": install_brutal_doom_archive, "Project Brutality": install_project_brutality_archive}


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def write_zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return path


def install(label: str, src: Path, dest: Path, workspace=None, **options) -> Path:
    return INSTALLERS[label](
        src,
        dest,
        dest.with_suffix(".json"),
        workspace or file_workspace(dest.parent / "backups", WORKSPACE_LOGGER),
        LOGGER,
        SOURCE,
        clock=FakeClock(),
        **options,
    )


def installed_metadata(dest: Path) -> dict[str, str]:
    return json.loads(dest.with_suffix(".json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("label", INSTALLERS)
def test_missing_download_is_reported_outside_a_dry_run(tmp_path: Path, label: str) -> None:
    src = tmp_path / "missing.zip"

    with pytest.raises(DoomDeckError, match=f"^{label} download is missing: {src}$"):
        install(label, src, tmp_path / "mods" / "mod.pk3")


@pytest.mark.parametrize("label", INSTALLERS)
def test_dry_run_without_the_download_only_reports_the_install(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, label: str
) -> None:
    src = tmp_path / "missing.zip"
    dest = tmp_path / "mods" / "mod.pk3"

    with caplog.at_level(logging.INFO):
        install(label, src, dest, dry_run_workspace(tmp_path / "backups", WORKSPACE_LOGGER), dry_run=True)

    assert use_case_messages(caplog) == [f"Install {label} archive: {src} -> {dest}"]
    assert not dest.exists()


@pytest.mark.parametrize("label", INSTALLERS)
def test_dry_run_without_the_download_reuses_a_payload_recorded_without_a_source(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, label: str
) -> None:
    dest = tmp_path / "mods" / "mod.pk3"
    dest.parent.mkdir()
    dest.write_bytes(b"payload")
    dest.with_suffix(".json").write_text(
        json.dumps({"source_sha256": "", "installed_sha256": sha256_file(dest), **SOURCE}), encoding="utf-8"
    )

    with caplog.at_level(logging.INFO):
        install(label, tmp_path / "missing.zip", dest, dry_run_workspace(tmp_path / "backups", WORKSPACE_LOGGER), dry_run=True)

    assert use_case_messages(caplog) == [f"{label} already current: {dest}"]


@pytest.mark.parametrize("label", INSTALLERS)
def test_install_records_where_and_when_the_payload_came_from(tmp_path: Path, label: str) -> None:
    src = tmp_path / "mod.pk3"
    src.write_bytes(b"payload")
    dest = tmp_path / "Doom" / "mods" / "mod.pk3"

    install(label, src, dest)

    metadata = installed_metadata(dest)
    assert metadata["installed"] == str(dest)
    assert metadata["source_sha256"] == sha256_file(src)
    assert metadata["installed_sha256"] == sha256_file(dest)
    assert metadata["generated_at"] == "2026-06-12T12:00:00"
    assert "payload_member" not in metadata
    assert dest.with_suffix(".json").read_text(encoding="utf-8") == json.dumps(metadata, indent=2) + "\n"


@pytest.mark.parametrize("label", INSTALLERS)
def test_identical_rerun_reports_the_payload_as_current_without_writing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, label: str
) -> None:
    src = tmp_path / "mod.pk3"
    src.write_bytes(b"payload")
    dest = tmp_path / "mods" / "mod.pk3"
    install(label, src, dest)
    workspace = RecordingWorkspace(file_workspace(tmp_path / "backups", WORKSPACE_LOGGER))

    with caplog.at_level(logging.INFO):
        install(label, src, dest, workspace)

    assert workspace.calls == []
    assert use_case_messages(caplog) == [f"{label} already current: {dest}"]


@pytest.mark.parametrize("label", INSTALLERS)
def test_rerun_with_new_source_details_refreshes_the_metadata(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, label: str
) -> None:
    src = tmp_path / "mod.pk3"
    src.write_bytes(b"payload")
    dest = tmp_path / "mods" / "mod.pk3"
    install(label, src, dest)
    metadata_path = dest.with_suffix(".json")

    with caplog.at_level(logging.INFO):
        INSTALLERS[label](
            src,
            dest,
            metadata_path,
            file_workspace(tmp_path / "backups", WORKSPACE_LOGGER),
            LOGGER,
            {**SOURCE, "source_path": "/elsewhere/mod.zip"},
            clock=FakeClock(),
        )

    refreshed = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert refreshed["source_path"] == "/elsewhere/mod.zip"
    assert metadata_path.read_text(encoding="utf-8") == json.dumps(refreshed, indent=2) + "\n"
    assert use_case_messages(caplog) == [
        f"Refresh {label} source metadata: {metadata_path}",
        f"{label} already current: {dest}",
    ]


@pytest.mark.parametrize("label", INSTALLERS)
def test_install_replaces_a_temporary_file_left_by_an_interrupted_install(tmp_path: Path, label: str) -> None:
    src = tmp_path / "mod.pk3"
    src.write_bytes(b"payload")
    dest = tmp_path / "mods" / "mod.pk3"
    dest.parent.mkdir()
    leftover = dest.parent / "mod.pk3.tmp"
    leftover.write_bytes(b"partial")

    install(label, src, dest)

    assert dest.read_bytes() == b"payload"
    assert not leftover.exists()


def test_payload_without_a_file_does_not_match_its_metadata(tmp_path: Path) -> None:
    metadata_path = tmp_path / "mod.json"
    metadata_path.write_text(json.dumps({"installed_sha256": "0" * 64}), encoding="utf-8")

    assert installed_payload_matches(tmp_path / "missing.pk3", metadata_path) is False


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root can read a file with mode 000")
def test_unreadable_payload_does_not_match_its_metadata(tmp_path: Path) -> None:
    payload = tmp_path / "mod.pk3"
    payload.write_bytes(b"payload")
    metadata_path = tmp_path / "mod.json"
    metadata_path.write_text(json.dumps({"installed_sha256": sha256_file(payload)}), encoding="utf-8")
    payload.chmod(0)
    try:
        assert installed_payload_matches(payload, metadata_path) is False
    finally:
        payload.chmod(0o644)


def test_project_brutality_wad_is_installed_as_is_even_when_it_is_a_zip(tmp_path: Path) -> None:
    src = write_zip(tmp_path / "pb.wad", {"pb/zscript.txt": b"code"})

    dest = install("Project Brutality", src, tmp_path / "mods" / "pb.pk3")

    assert dest.read_bytes() == src.read_bytes()


def test_project_brutality_repack_keeps_member_dates_and_permissions(tmp_path: Path) -> None:
    src = tmp_path / "pb.zip"
    with zipfile.ZipFile(src, "w") as archive:
        info = zipfile.ZipInfo("pb-main/zscript.txt", date_time=(2024, 5, 6, 7, 8, 10))
        info.external_attr = 0o100640 << 16
        archive.writestr(info, b"code")

    dest = install("Project Brutality", src, tmp_path / "mods" / "pb.pk3")

    with zipfile.ZipFile(dest) as installed:
        (member,) = installed.infolist()
    assert (member.filename, member.date_time, member.external_attr) == (
        "zscript.txt",
        (2024, 5, 6, 7, 8, 10),
        0o100640 << 16,
    )


def test_project_brutality_repack_skips_unsafe_entries_and_keeps_the_rest(tmp_path: Path) -> None:
    src = write_zip(tmp_path / "pb.zip", {"../evil.txt": b"evil", "zscript.txt": b"code", "maps/map01.wad": b"map"})

    dest = install("Project Brutality", src, tmp_path / "mods" / "pb.pk3")

    with zipfile.ZipFile(dest) as installed:
        assert installed.namelist() == ["zscript.txt", "maps/map01.wad"]


@pytest.mark.parametrize(
    ("members", "message"),
    [
        ({}, "Project Brutality archive has no files: {src}"),
        ({"../evil.txt": b"evil"}, "Project Brutality archive had no safe file entries: {src}"),
    ],
)
def test_project_brutality_archive_without_usable_files_is_rejected(
    tmp_path: Path, members: dict[str, bytes], message: str
) -> None:
    src = write_zip(tmp_path / "pb.zip", members)
    dest = tmp_path / "mods" / "pb.pk3"

    with pytest.raises(DoomDeckError) as raised:
        install("Project Brutality", src, dest)

    assert str(raised.value) == message.format(src=src)
    assert not dest.exists()


def test_brutal_doom_wad_download_is_installed_as_is(tmp_path: Path) -> None:
    src = tmp_path / "brutal.wad"
    src.write_bytes(b"PWAD")

    dest = install("Brutal Doom", src, tmp_path / "mods" / "brutal.wad")

    assert dest.read_bytes() == b"PWAD"


def test_brutal_doom_zip_that_is_itself_the_mod_is_installed_whole(tmp_path: Path) -> None:
    src = write_zip(tmp_path / "brutal.zip", {"brutal/GAMEINFO.txt": b"info", "brutal/zscript.txt": b"code"})

    dest = install("Brutal Doom", src, tmp_path / "mods" / "brutal.pk3")

    assert dest.read_bytes() == src.read_bytes()
    assert "payload_member" not in installed_metadata(dest)


def test_brutal_doom_download_of_another_file_type_is_rejected(tmp_path: Path) -> None:
    src = tmp_path / "brutal.txt"
    src.write_text("not a mod", encoding="utf-8")

    with pytest.raises(DoomDeckError) as raised:
        install("Brutal Doom", src, tmp_path / "mods" / "brutal.pk3")

    assert str(raised.value) == f"Brutal Doom file should be a .pk3/.wad/.zip, got: {src}"


def test_project_brutality_archive_with_more_files_than_a_plain_zip_holds_is_repacked(tmp_path: Path) -> None:
    file_count = 0xFFFF + 1
    src = tmp_path / "pb.zip"
    with zipfile.ZipFile(src, "w") as archive:
        for index in range(file_count):
            archive.writestr(f"pb/sprites/s{index}.png", b"")

    dest = install("Project Brutality", src, tmp_path / "mods" / "pb.pk3")

    with zipfile.ZipFile(dest) as installed:
        assert len(installed.infolist()) == file_count


@pytest.mark.usefixtures("ascii_locale")
def test_metadata_with_non_ascii_text_is_read_as_utf8_under_any_locale(tmp_path: Path) -> None:
    payload = tmp_path / "mod.pk3"
    payload.write_bytes(b"payload")
    metadata_path = tmp_path / "mod.json"
    metadata_path.write_text(
        json.dumps({"installed_sha256": sha256_file(payload), "source_title": "Café"}, ensure_ascii=False),
        encoding="utf-8",
    )

    assert installed_payload_matches(payload, metadata_path) is True
