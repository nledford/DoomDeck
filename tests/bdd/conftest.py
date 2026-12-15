"""Shared pytest-bdd fixtures for the DoomDeck feature scenarios."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from doomdeck.domain.graphics import HardwareInfo


@pytest.fixture
def bdd_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr("doomdeck.application.graphics.detect_hardware", lambda: HardwareInfo())
    return {
        "root": tmp_path / "Doom",
        "steam_root": tmp_path / "Steam",
        "monkeypatch": monkeypatch,
    }
