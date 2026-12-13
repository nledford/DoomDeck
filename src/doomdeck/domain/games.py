"""Supported non-Doom games and their user-owned data sources."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GameDefinition:
    id: str
    name: str
    iwads: tuple[str, ...]
    steam_app_ids: tuple[str, ...] = ()
    companions: tuple[str, ...] = ()


GAMES: tuple[GameDefinition, ...] = (
    GameDefinition("heretic", "Heretic", ("heretic.wad",), ("2390", "3286930")),
    GameDefinition("hexen", "Hexen", ("hexen.wad",), ("2360", "3286930")),
    GameDefinition("strife", "Strife", ("strife1.wad",), ("317040",), ("voices.wad",)),
    GameDefinition("chex", "Chex Quest", ("chex.wad",)),
    GameDefinition("chex3", "Chex Quest 3", ("chex3.wad",)),
)
