"""Helpers shared by the pytest-bdd feature step modules."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from doomdeck.domain.paths import build_dirs

FEATURES_DIR = Path(__file__).parent.parent / "features"
LOGGER = logging.getLogger("test")


def managed_dirs(context: dict[str, Any]):
    """Return the managed DoomDeck directories for the scenario root."""
    return build_dirs(context["root"])


def steam_shortcuts_path(context: dict[str, Any]) -> Path:
    """Return the scenario Steam user's shortcuts.vdf path."""
    return context["steam_root"] / "userdata" / "123" / "config" / "shortcuts.vdf"
