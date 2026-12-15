"""Steam library values and identifiers DoomDeck reasons about."""
from __future__ import annotations

import dataclasses


def compat_mapping_key(appid: int) -> str:
    """Return the unsigned key Steam uses for a shortcut appid in config files."""
    return str(appid & 0xFFFFFFFF)


@dataclasses.dataclass(frozen=True)
class SteamShortcut:
    """One non-Steam shortcut entry read from shortcuts.vdf."""

    appname: str
    exe: str
    appid: int | None


@dataclasses.dataclass(frozen=True)
class ShortcutUpdate:
    """Result of adding or updating one non-Steam shortcut, with the rendered shortcuts.vdf bytes."""

    appid: int
    key: str
    created: bool
    removed: tuple[str, ...]
    content: bytes
