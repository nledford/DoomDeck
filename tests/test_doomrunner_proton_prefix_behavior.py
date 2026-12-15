"""Finding the Proton-prefix options.json of the managed Doom Runner shortcut from shortcuts.vdf."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from doomdeck.application.steam import doomrunner_shortcut_proton_options_paths
from doomdeck.domain.models import SteamInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.binary_vdf import BinaryVDF
from doomdeck.infrastructure.steam_library import VdfSteamLibrary
from doomdeck.infrastructure.steam_shortcuts import empty_shortcuts_root

LOGGER = logging.getLogger("test")


def _steam(tmp_path: Path) -> SteamInfo:
    steam_root = tmp_path / "Steam"
    shortcuts = steam_root / "userdata" / "123" / "config" / "shortcuts.vdf"
    shortcuts.parent.mkdir(parents=True)
    return SteamInfo(steam_root, "123", shortcuts, (), None)


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root can read a file with mode 000")
def test_unreadable_shortcuts_file_skips_the_proton_prefix_with_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    steam = _steam(tmp_path)
    assert steam.shortcuts_vdf is not None
    steam.shortcuts_vdf.write_bytes(BinaryVDF.dumps(empty_shortcuts_root()))
    steam.shortcuts_vdf.chmod(0)
    try:
        with caplog.at_level(logging.WARNING):
            paths = doomrunner_shortcut_proton_options_paths(steam, build_dirs(tmp_path / "Doom"), VdfSteamLibrary(), LOGGER)
    finally:
        steam.shortcuts_vdf.chmod(0o644)

    assert paths == []
    assert "Could not read Steam shortcuts" in caplog.text
