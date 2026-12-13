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
    profile: str | None = None
    requires: tuple[str, ...] = ()


GAMES: tuple[GameDefinition, ...] = (
    GameDefinition("heretic", "Heretic", ("heretic.wad",), ("2390", "3286930")),
    GameDefinition("hexen", "Hexen", ("hexen.wad",), ("2360", "3286930")),
    GameDefinition("strife", "Strife", ("strife1.wad",), ("317040",), ("voices.wad",)),
    GameDefinition("chex", "Chex Quest", ("chex.wad",)),
    GameDefinition("chex3", "Chex Quest 3", ("chex3.wad",)),
    GameDefinition("freedoom1", "Freedoom: Phase 1", ("freedoom1.wad",), profile="classic"),
    GameDefinition("freedoom2", "Freedoom: Phase 2", ("freedoom2.wad",), profile="classic"),
    GameDefinition("freedm", "FreeDM", ("freedm.wad",), profile="classic"),
    GameDefinition(
        "hexen-deathkings", "Hexen: Deathkings of the Dark Citadel", ("hexdd.wad",),
        ("2370", "3286930"), profile="hexen", requires=("hexen.wad",),
    ),
    GameDefinition(
        "strife-veteran", "Strife: Veteran Edition", ("sve.wad",),
        ("317040",), ("voices.wad",), profile="strife", requires=("strife1.wad",),
    ),
)
