from __future__ import annotations

import datetime
from collections.abc import Callable
from pathlib import Path

import pytest
from fakes import FakeClock

from doomdeck.application.presets import build_preset_manifest
from doomdeck.domain.downloads import (
    DownloadPolicy,
    DownloadVerification,
    safe_download_name,
)
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.mods import (
    BRUTAL_DOOM_MOD,
    PROJECT_BRUTALITY_MOD,
    InstalledModMetadata,
    ModSource,
)
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.timestamps import second_stamp, unique_stamp


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.invalid/files/BOX/", "BOX"),
        ("https://example.invalid/get/Mod.PK3?token=abc", "Mod.PK3"),
        ("my mod (v2).zip", "my-mod-v2-.zip"),
        ("-Xmod.wadX.", "Xmod.wadX"),
        ("https://example.invalid/???", "fallback.zip"),
    ],
)
def test_safe_download_name_keeps_the_last_path_segment_as_a_plain_file_name(url: str, expected: str) -> None:
    assert safe_download_name(url, "fallback.zip") == expected


def test_backup_stamps_sort_by_time_and_keep_microseconds() -> None:
    moment = datetime.datetime(2026, 1, 2, 3, 4, 5, 678)

    assert second_stamp(moment) == "20260102-030405"
    assert unique_stamp(moment) == "20260102-030405-000678"


def test_managed_mods_define_canonical_aliases_and_metadata_paths(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    assert BRUTAL_DOOM_MOD.alias_path(dirs.brutal) == dirs.brutal / "brutal-doom.pk3"
    assert BRUTAL_DOOM_MOD.metadata_path(dirs.brutal) == dirs.brutal / "brutal-doom.json"
    assert PROJECT_BRUTALITY_MOD.alias_path(dirs.project_brutality) == dirs.project_brutality / "project-brutality.pk3"
    assert PROJECT_BRUTALITY_MOD.metadata_path(dirs.project_brutality) == dirs.project_brutality / "project-brutality.json"


def test_installed_mod_metadata_keeps_source_provenance_explicit(tmp_path) -> None:
    installed = tmp_path / "brutal-doom.pk3"

    metadata = InstalledModMetadata(
        mod=BRUTAL_DOOM_MOD,
        installed=installed,
        source_sha256="source-sha",
        installed_sha256="installed-sha",
        payload_member="BrutalDoom.pk3",
        source={"source_type": "moddb", "source_page_url": "https://www.moddb.com/mods/brutal-doom"},
        generated_at="2026-06-12T12:00:00",
    ).as_json_object()

    assert metadata["name"] == "Brutal Doom"
    assert metadata["installed"] == str(installed)
    assert metadata["source_sha256"] == "source-sha"
    assert metadata["installed_sha256"] == "installed-sha"
    assert metadata["payload_member"] == "BrutalDoom.pk3"
    assert metadata["source_type"] == "moddb"
    assert metadata["generated_at"] == "2026-06-12T12:00:00"


def test_download_policy_uses_https_and_host_allowlists() -> None:
    policy = DownloadPolicy.for_hosts({"moddb.com"})

    policy.validate_url("https://www.moddb.com/downloads/mirror/123")

    try:
        policy.validate_url("http://www.moddb.com/downloads/mirror/123")
    except DoomDeckError as exc:
        assert "must use https" in str(exc)
    else:
        raise AssertionError("expected non-https URL to be rejected")

    try:
        policy.validate_url("https://example.test/file.pk3")
    except DoomDeckError as exc:
        assert "not allowed" in str(exc)
    else:
        raise AssertionError("expected untrusted host to be rejected")


def test_preset_manifest_uses_managed_mod_identities(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    dirs.brutal.mkdir(parents=True)
    dirs.project_brutality.mkdir(parents=True)
    (dirs.brutal / "brutal-doom.pk3").write_bytes(b"brutal")
    (dirs.project_brutality / "project-brutality.pk3").write_bytes(b"project-brutality")

    manifest = build_preset_manifest(dirs, None, None, FakeClock())

    presets = {preset.name: preset for preset in manifest.presets}
    assert presets["Brutal Doom"].files == (dirs.brutal / "brutal-doom.pk3",)
    assert presets["Brutal Doom"].autoexec == dirs.uzdoom_config / "brutal" / "autoexec.cfg"
    assert presets["Project Brutality"].files == (dirs.project_brutality / "project-brutality.pk3",)
    assert presets["Project Brutality"].autoexec == dirs.uzdoom_config / "project-brutality" / "autoexec.cfg"
    assert manifest.model_dump(mode="json")["schema"] == "doom-deck-setup/preset-manifest/v1"


MODDB_SOURCE_VALUES = {
    "source_channel": "stable",
    "source_title": "Brutal Doom v22",
    "source_page_url": "https://www.moddb.com/mods/brutal-doom/downloads/brutal-doom-v22",
    "source_filename": "brutal-doom-v22.zip",
    "source_updated": "2024-01-01",
    "source_md5": "0123456789abcdef",
}


def _moddb_source(**extra: str) -> ModSource:
    return ModSource.moddb(
        channel="stable",
        title="Brutal Doom v22",
        page_url="https://www.moddb.com/mods/brutal-doom/downloads/brutal-doom-v22",
        filename="brutal-doom-v22.zip",
        updated="2024-01-01",
        md5="0123456789abcdef",
        **extra,
    )


@pytest.mark.parametrize(
    ("build_source", "metadata"),
    [
        (
            lambda: ModSource.local_file(Path("/downloads/brutal-doom.pk3")),
            {"source_type": "local_file", "source_path": "/downloads/brutal-doom.pk3"},
        ),
        (
            lambda: ModSource.local_existing(Path("/doom/mods/brutal-doom/brutal-doom.pk3")),
            {"source_type": "local_existing", "source_path": "/doom/mods/brutal-doom/brutal-doom.pk3"},
        ),
        (
            lambda: ModSource.explicit_url("https://example.test/brutal-doom.pk3", "brutal-doom.pk3"),
            {
                "source_type": "explicit_url",
                "source_url": "https://example.test/brutal-doom.pk3",
                "source_filename": "brutal-doom.pk3",
            },
        ),
        (
            lambda: ModSource.github(url="https://api.github.com/repos/example/project/zipball/v1", tag="v1"),
            {
                "source_type": "github",
                "source_url": "https://api.github.com/repos/example/project/zipball/v1",
                "source_tag": "v1",
            },
        ),
        (_moddb_source, {"source_type": "moddb", **MODDB_SOURCE_VALUES}),
        (
            lambda: _moddb_source(download_url="https://www.moddb.com/downloads/mirror/1"),
            {
                "source_type": "moddb",
                **MODDB_SOURCE_VALUES,
                "source_download_url": "https://www.moddb.com/downloads/mirror/1",
            },
        ),
    ],
    ids=["local-file", "local-existing", "explicit-url", "github", "moddb", "moddb-download-url"],
)
def test_mod_sources_record_their_provenance(build_source: Callable[[], ModSource], metadata: dict[str, str]) -> None:
    assert build_source().as_metadata() == metadata


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("https:///brutal-doom.pk3", "Download URL host is not allowed: <missing>. Allowed hosts: github.com, moddb.com"),
        (
            "https://example.test/brutal-doom.pk3",
            "Download URL host is not allowed: example.test. Allowed hosts: github.com, moddb.com",
        ),
    ],
)
def test_download_policy_names_the_rejected_host_and_allowed_hosts(url: str, message: str) -> None:
    policy = DownloadPolicy.for_hosts({"moddb.com", "GitHub.com"})

    with pytest.raises(DoomDeckError) as error:
        policy.validate_url(url)

    assert str(error.value) == message


def test_download_verification_reports_size_mismatch(tmp_path) -> None:
    path = tmp_path / "brutal-doom.pk3"
    path.write_bytes(b"1234")

    with pytest.raises(DoomDeckError) as error:
        DownloadVerification(expected_size=5).verify(path, "https://example.test/brutal-doom.pk3", sha256="", md5="")

    assert str(error.value) == "Download size mismatch for https://example.test/brutal-doom.pk3: expected 5 bytes, got 4 bytes"


@pytest.mark.parametrize(("expected_md5", "actual_md5"), [("abcdef", "abcdef"), ("ABCDEF", "abcdef"), ("abcdef", "ABCDEF")])
def test_download_verification_accepts_md5_in_any_case(tmp_path, expected_md5: str, actual_md5: str) -> None:
    path = tmp_path / "brutal-doom.pk3"
    path.write_bytes(b"1234")

    DownloadVerification(expected_md5=expected_md5).verify(path, "https://example.test/brutal-doom.pk3", sha256="", md5=actual_md5)


def test_download_verification_reports_md5_mismatch(tmp_path) -> None:
    path = tmp_path / "brutal-doom.pk3"
    path.write_bytes(b"1234")

    with pytest.raises(DoomDeckError) as error:
        DownloadVerification(expected_md5="abcdef").verify(path, "https://example.test/brutal-doom.pk3", sha256="", md5="012345")

    assert str(error.value) == "Download checksum mismatch for https://example.test/brutal-doom.pk3: expected md5 abcdef, got 012345"
