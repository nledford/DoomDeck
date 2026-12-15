from __future__ import annotations

import json
from pathlib import Path

import pytest

from doomdeck.application.content_groups import build_installed_content_groups
from doomdeck.application.managed_mods import (
    installed_payload_matches,
    metadata_matches,
)
from doomdeck.domain.models import Dirs
from doomdeck.domain.mods import BRUTAL_DOOM_MOD
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.files import sha256_file

SOURCE = {"source_type": "moddb", "source_channel": "stable"}
UNTRUSTED_METADATA = [
    pytest.param(b"[]", id="not-an-object"),
    pytest.param(b"\xff\xfe", id="not-utf8"),
    pytest.param(json.dumps({**SOURCE, "source_size": 7}).encode(), id="non-text-value"),
]


def _installed_brutal_doom(tmp_path: Path, metadata: bytes) -> tuple[Dirs, Path, Path]:
    dirs = build_dirs(tmp_path / "Doom")
    payload = BRUTAL_DOOM_MOD.alias_path(dirs.brutal)
    payload.parent.mkdir(parents=True, exist_ok=True)
    payload.write_bytes(b"pk3")
    metadata_path = BRUTAL_DOOM_MOD.metadata_path(dirs.brutal)
    metadata_path.write_bytes(metadata)
    return dirs, payload, metadata_path


def _brutal_doom_item_metadata(dirs: Dirs, payload: Path) -> dict[str, str]:
    groups = build_installed_content_groups(dirs, None)["mods"]
    return next(dict(item.metadata) for group in groups for item in group.items if item.path == payload)


def test_trusted_mod_metadata_matches_and_describes_the_mod(tmp_path: Path) -> None:
    dirs, payload, metadata_path = _installed_brutal_doom(tmp_path, b"{}")
    metadata = {**SOURCE, "installed": str(payload), "installed_sha256": sha256_file(payload)}
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    assert metadata_matches(metadata_path, SOURCE, list(SOURCE))
    assert installed_payload_matches(payload, metadata_path)
    assert _brutal_doom_item_metadata(dirs, payload).items() >= SOURCE.items()


@pytest.mark.parametrize("content", UNTRUSTED_METADATA)
def test_untrusted_mod_metadata_never_matches_the_installed_mod(tmp_path: Path, content: bytes) -> None:
    _, _, metadata_path = _installed_brutal_doom(tmp_path, content)

    assert not metadata_matches(metadata_path, SOURCE, list(SOURCE))


def test_mod_metadata_with_a_non_text_value_does_not_vouch_for_the_payload(tmp_path: Path) -> None:
    _, payload, metadata_path = _installed_brutal_doom(tmp_path, b"{}")
    metadata_path.write_text(json.dumps({"installed_sha256": sha256_file(payload), "source_size": 7}), encoding="utf-8")

    assert not installed_payload_matches(payload, metadata_path)


@pytest.mark.parametrize("content", UNTRUSTED_METADATA)
def test_content_groups_ignore_untrusted_mod_metadata(tmp_path: Path, content: bytes) -> None:
    dirs, payload, _ = _installed_brutal_doom(tmp_path, content)

    assert "source_type" not in _brutal_doom_item_metadata(dirs, payload)


def test_mod_metadata_absent_and_empty_values_match_each_other(tmp_path: Path) -> None:
    _, _, metadata_path = _installed_brutal_doom(tmp_path, json.dumps({"source_type": "moddb", "source_md5": ""}).encode())

    assert metadata_matches(metadata_path, {"source_type": "moddb", "source_channel": ""}, ["source_type", "source_channel", "source_md5"])
    assert not metadata_matches(metadata_path, {"source_type": "moddb", "source_channel": "stable"}, ["source_type", "source_channel"])


def test_content_groups_describe_the_file_mod_metadata_says_is_installed(tmp_path: Path) -> None:
    dirs, _, metadata_path = _installed_brutal_doom(tmp_path, b"{}")
    renamed = dirs.brutal / "brutal-doom-v22.pk3"
    renamed.write_bytes(b"pk3")
    metadata_path.write_text(json.dumps({**SOURCE, "installed": str(renamed)}), encoding="utf-8")

    assert _brutal_doom_item_metadata(dirs, renamed).items() >= SOURCE.items()
    assert "source_type" not in _brutal_doom_item_metadata(dirs, BRUTAL_DOOM_MOD.alias_path(dirs.brutal))
