"""Core DoomDeck domain data structures."""
from __future__ import annotations

import dataclasses
import enum
from pathlib import Path


class DoomDeckError(RuntimeError):
    """A predictable setup/validation error with a human-actionable message."""


@dataclasses.dataclass(frozen=True)
class Dirs:
    root: Path
    tools: Path
    doomrunner: Path
    ports: Path
    uzdoom: Path
    iwads: Path
    pwads: Path
    mods: Path
    brutal: Path
    project_brutality: Path
    configs: Path
    xdg_config: Path
    xdg_data: Path
    doomrunner_config: Path
    uzdoom_config: Path
    steam_input_config: Path
    launchers: Path
    saves: Path
    screenshots: Path
    logs: Path
    backups: Path
    downloads: Path
    docs: Path


@dataclasses.dataclass(frozen=True)
class SteamInfo:
    steam_root: Path | None
    user_id: str | None
    shortcuts_vdf: Path | None
    library_folders: tuple[Path, ...]
    app_install_dir: Path | None
    localconfig_vdf: Path | None = None


class ValidationLevel(str, enum.Enum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def from_value(cls, value: ValidationLevel | str) -> ValidationLevel:
        if isinstance(value, cls):
            return value
        return cls(value)


@dataclasses.dataclass
class ValidationItem:
    level: ValidationLevel
    message: str
