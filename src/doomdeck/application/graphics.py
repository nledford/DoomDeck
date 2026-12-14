"""Graphics recommendations and persistent user selections."""
from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import Any

from doomdeck.domain.device import DeviceProfile
from doomdeck.domain.graphics import GraphicsSettings, HardwareInfo
from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure.hardware import detect_hardware


@dataclasses.dataclass(frozen=True)
class GraphicsRequest:
    """Graphics choices the user made for one install run."""

    preset: str | None = None
    resolution: str | None = None
    fps: str | None = None
    monitor_index: int | None = None
    redetect: bool = False
    reapply: bool = False


@dataclasses.dataclass(frozen=True)
class GraphicsState:
    settings: GraphicsSettings
    recommended: str
    reason: str
    observations: tuple[str, ...]


def recommend_graphics(device: DeviceProfile, hardware: HardwareInfo) -> tuple[str, str]:
    if device.deck:
        return "deck", "Steam Deck detected; docked displays can still use native resolution"
    physical = [gpu for gpu in hardware.gpus if gpu.kind in {"discrete", "integrated"}]
    if len(physical) != 1:
        return "balanced", "Rendering GPU is unknown or ambiguous; using conservative defaults"
    gpu = physical[0]
    high_nvidia = re.search(r"\b(?:geforce\s+)?rtx\s*(?:30[6-9]0|40[6-9]0|50[6-9]0)\b", gpu.name, re.IGNORECASE)
    if gpu.kind == "discrete" and high_nvidia:
        if not hardware.displays:
            return "balanced", f"Known GPU {gpu.name}, but the active display is unknown"
        largest = max(hardware.displays, key=lambda display: display.width * display.height)
        if largest.width * largest.height > 3840 * 2160:
            return "balanced", f"{largest.width}x{largest.height} exceeds the conservative High recommendation"
        return "high", f"Known GPU {gpu.name} and observed display up to {largest.width}x{largest.height}; actual Proton GPU may differ"
    return "balanced", f"Conservative recommendation for observed GPU: {gpu.name}"


def describe_hardware(hardware: HardwareInfo) -> tuple[str, ...]:
    lines = [
        f"Display {display.name}: {display.width}x{display.height}"
        + (f" at {display.refresh_hz:g} Hz" if display.refresh_hz is not None else "")
        + (" (primary)" if display.primary else "")
        + f" [{display.source}]"
        for display in hardware.displays
    ]
    if not lines:
        lines.append(hardware.display_note)
    lines.extend(f"GPU: {gpu.name} ({gpu.kind}; {gpu.driver or 'driver unknown'})" for gpu in hardware.gpus)
    if not hardware.gpus:
        lines.append(hardware.gpu_note)
    lines.append("Detected displays and GPUs may differ from the monitor and GPU Steam/Proton uses")
    return tuple(lines)


def load_graphics_state(path: Path) -> GraphicsState | None:
    if not path.exists():
        return None
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != 1:
            raise ValueError("unsupported graphics settings version")
        selected = data["settings"]
        preset = selected["preset"]
        width, height, fps, monitor = (selected[key] for key in ("width", "height", "fps", "monitor"))
        if preset not in {"deck", "balanced", "high", "custom"}:
            raise ValueError("unknown graphics preset")
        if (width is None) != (height is None):
            raise ValueError("resolution requires both width and height")
        if width is not None and (type(width) is not int or type(height) is not int or width <= 0 or height <= 0):
            raise ValueError("invalid resolution")
        if fps is not None and (type(fps) is not int or fps < 0):
            raise ValueError("invalid FPS cap")
        if type(monitor) is not int or monitor < 0:
            raise ValueError("invalid monitor index")
        recommended, reason, observations = data["recommended"], data["reason"], data["observations"]
        if recommended not in {"deck", "balanced", "high"} or not isinstance(reason, str):
            raise ValueError("invalid recommendation")
        if not isinstance(observations, list) or not all(isinstance(item, str) for item in observations):
            raise ValueError("invalid hardware observations")
        return GraphicsState(GraphicsSettings(preset, width, height, fps, monitor), recommended, reason, tuple(observations))
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        raise DoomDeckError(f"Invalid graphics settings: {path}: {exc}") from exc


def resolve_graphics(request: GraphicsRequest, config_dir: Path, device: DeviceProfile) -> tuple[GraphicsState, bool]:
    state = load_graphics_state(config_dir / "graphics.json")
    requested = request.preset
    redetect = request.redetect
    has_existing_ini = any((config_dir / "uzdoom" / name / "uzdoom.ini").exists() for name in ("classic", "modern"))
    if state is None or redetect or requested == "auto":
        hardware = detect_hardware()
        recommended, reason = recommend_graphics(device, hardware)
        observations = describe_hardware(hardware)
    else:
        recommended, reason, observations = state.recommended, state.reason, state.observations
    selected = state.settings if state else GraphicsSettings("custom" if has_existing_ini else recommended)
    if requested:
        selected = dataclasses.replace(selected, preset=recommended if requested == "auto" else requested)
    resolution = request.resolution
    if resolution is not None:
        width, height = (None, None) if resolution == "native" else tuple(map(int, resolution.lower().split("x")))
        selected = dataclasses.replace(selected, width=width, height=height)
    fps = request.fps
    if fps is not None:
        selected = dataclasses.replace(selected, fps=0 if fps == "uncapped" else int(fps))
    monitor = request.monitor_index
    if monitor is not None:
        selected = dataclasses.replace(selected, monitor=monitor)
    apply = not has_existing_ini or bool(requested or resolution is not None or fps is not None or monitor is not None or request.reapply)
    return GraphicsState(selected, recommended, reason, observations), apply


def graphics_apply_fields(request: GraphicsRequest, settings: GraphicsSettings) -> tuple[set[str] | None, set[str] | None]:
    full = bool(request.preset or request.reapply)
    if full and settings.preset != "custom":
        return None, None
    engine: set[str] = set()
    launcher: set[str] = set()
    if request.reapply and settings.preset == "custom":
        if settings.width is not None:
            engine.update(("width", "height"))
            launcher.update(("width", "height"))
        if settings.fps is not None:
            engine.add("fps")
        if settings.monitor:
            launcher.add("monitor")
    if request.resolution is not None:
        engine.update(("width", "height"))
        launcher.update(("width", "height"))
    if request.fps is not None:
        engine.add("fps")
    if request.monitor_index is not None:
        launcher.add("monitor")
    return engine, launcher


def graphics_state_json(state: GraphicsState) -> str:
    return json.dumps({"version": 1, **dataclasses.asdict(state)}, indent=2) + "\n"


def graphics_plan(state: GraphicsState, apply: bool) -> list[str]:
    settings = state.settings
    resolution = f"{settings.width}x{settings.height}" if settings.width is not None else "native / game default"
    fps = "uncapped" if settings.fps == 0 else str(settings.fps) if settings.fps is not None else "preset default"
    return [
        *state.observations,
        f"Recommended graphics: {state.recommended} ({state.reason})",
        f"Selected graphics: {settings.preset}; resolution {resolution}; FPS {fps}; Doom Runner monitor index {settings.monitor}",
        "Apply graphics settings" if apply else "Preserve existing graphics settings",
    ]
