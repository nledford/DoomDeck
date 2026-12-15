"""Hardware observations and explicitly selected graphics settings."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

SCHEMA_CONFIG = ConfigDict(frozen=True, extra="ignore")


@dataclass(frozen=True)
class DisplayInfo:
    name: str
    width: int
    height: int
    refresh_hz: float | None
    primary: bool
    source: str


@dataclass(frozen=True)
class GPUInfo:
    name: str
    kind: str
    driver: str


@dataclass(frozen=True)
class HardwareInfo:
    displays: tuple[DisplayInfo, ...] = ()
    gpus: tuple[GPUInfo, ...] = ()
    display_note: str = "Display detection unavailable"
    gpu_note: str = "GPU detection unavailable"


@dataclass(frozen=True)
class GraphicsSettings:
    preset: str
    width: int | None = None
    height: int | None = None
    fps: int | None = None
    monitor: int = 0


@dataclass(frozen=True)
class GraphicsState:
    settings: GraphicsSettings
    recommended: str
    reason: str
    observations: tuple[str, ...]


class GraphicsSettingsDocument(BaseModel):
    """The `settings` object of graphics.json."""

    model_config = SCHEMA_CONFIG

    preset: Literal["deck", "balanced", "high", "custom"]
    width: StrictInt | None = Field(gt=0)
    height: StrictInt | None = Field(gt=0)
    fps: StrictInt | None = Field(ge=0)
    monitor: StrictInt = Field(ge=0)

    @model_validator(mode="before")
    @classmethod
    def _require_object(cls, data: object) -> object:
        if not isinstance(data, Mapping):
            # Pydantic reports only a ValueError as a validation problem; a TypeError would escape as a crash.
            raise ValueError("Input should be an object")  # noqa: TRY004
        return data

    @model_validator(mode="after")
    def _require_complete_resolution(self) -> GraphicsSettingsDocument:
        if (self.width is None) != (self.height is None):
            raise ValueError("resolution requires both width and height")
        return self


class GraphicsStateDocument(BaseModel):
    """graphics.json: the graphics settings DoomDeck saved on the last install."""

    model_config = SCHEMA_CONFIG

    version: Literal[1]
    settings: GraphicsSettingsDocument
    recommended: Literal["deck", "balanced", "high"]
    reason: StrictStr
    observations: tuple[StrictStr, ...]

    def to_state(self) -> GraphicsState:
        settings = self.settings
        return GraphicsState(
            GraphicsSettings(settings.preset, settings.width, settings.height, settings.fps, settings.monitor),
            self.recommended,
            self.reason,
            self.observations,
        )
