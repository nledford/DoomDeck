from __future__ import annotations

import json
import logging
import re

import pytest

from doomdeck.application.validation import validate_installation
from doomdeck.domain.models import Dirs, DoomDeckError, SteamInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.steam_library import VdfSteamLibrary


def _device_line(dirs: Dirs) -> str:
    report = validate_installation(
        dirs, SteamInfo(None, None, None, (), None), logging.getLogger("test"), dry_run=True, steam_library=VdfSteamLibrary()
    )
    return report[0].message


def _dirs_with_device_file(tmp_path, content: bytes) -> Dirs:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.configs.mkdir(parents=True)
    (dirs.configs / "device.json").write_bytes(content)
    return dirs


def test_installation_without_a_device_file_is_a_legacy_deck_install(tmp_path) -> None:
    assert _device_line(build_dirs(tmp_path / "Doom")) == "Device profile: deck (legacy installation)"


@pytest.mark.parametrize("mode", ["deck", "handheld", "desktop", "unknown"])
def test_saved_device_profile_is_read_back(tmp_path, mode: str) -> None:
    dirs = _dirs_with_device_file(tmp_path, json.dumps({"mode": mode, "evidence": "DMI: Example", "extra": 1}).encode())

    assert _device_line(dirs) == f"Device profile: {mode} (DMI: Example)"


INVALID_DEVICE_FILES = [
    pytest.param(json.dumps({"mode": "steamdeck", "evidence": "x"}).encode(), id="unknown-mode"),
    pytest.param(json.dumps({"mode": None, "evidence": "x"}).encode(), id="null-mode"),
    pytest.param(json.dumps({"mode": ["deck"], "evidence": "x"}).encode(), id="list-mode"),
    pytest.param(json.dumps({"evidence": "x"}).encode(), id="no-mode"),
    pytest.param(json.dumps({"mode": "deck"}).encode(), id="no-evidence"),
    pytest.param(json.dumps({"mode": "deck", "evidence": 7}).encode(), id="number-evidence"),
    pytest.param(json.dumps({"mode": "deck", "evidence": None}).encode(), id="null-evidence"),
    pytest.param(json.dumps([{"mode": "deck", "evidence": "x"}]).encode(), id="list"),
    pytest.param(json.dumps("deck").encode(), id="text"),
    pytest.param(b"{", id="invalid-json"),
    pytest.param(b"\xff\xfe", id="invalid-utf8"),
]


@pytest.mark.parametrize("content", INVALID_DEVICE_FILES)
def test_malformed_device_profile_is_rejected(tmp_path, content: bytes) -> None:
    dirs = _dirs_with_device_file(tmp_path, content)

    with pytest.raises(DoomDeckError, match=f"^Invalid device profile: {re.escape(str(dirs.configs / 'device.json'))}: "):
        _device_line(dirs)
