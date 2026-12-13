"""Hardware observations and explicitly selected graphics settings."""
from __future__ import annotations

from dataclasses import dataclass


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
