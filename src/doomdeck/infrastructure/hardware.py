"""Best-effort, read-only observations of displays and Vulkan devices."""
from __future__ import annotations

import json
import os
import re
import selectors
import subprocess
import time
from pathlib import Path

from doomdeck.domain.graphics import DisplayInfo, GPUInfo, HardwareInfo

_TIMEOUT = 2.0
_MAX_OUTPUT = 1024 * 1024
_PCI_ROOT = Path("/sys/bus/pci/devices")


def _run(*command: str) -> str | None:
    """Capture a bounded amount of output without allowing a probe to hang."""
    env = os.environ.copy()
    env.update(LC_ALL="C", LANG="C")
    try:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as proc:
            assert proc.stdout is not None
            chunks: list[bytes] = []
            size = 0
            deadline = time.monotonic() + _TIMEOUT
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(proc.stdout, selectors.EVENT_READ)
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            return None
                        chunk = os.read(proc.stdout.fileno(), min(65536, _MAX_OUTPUT + 1 - size))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        size += len(chunk)
                        if size > _MAX_OUTPUT:
                            return None
                remaining = deadline - time.monotonic()
                if remaining <= 0 or proc.wait(timeout=remaining) != 0:
                    return None
                return b"".join(chunks).decode("utf-8", errors="replace")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    except (OSError, subprocess.TimeoutExpired):
        return None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not 0 < value < 1_000_000:
        return None
    return float(value)


def _dimensions(width: object, height: object) -> tuple[int, int] | None:
    if (isinstance(width, int) and not isinstance(width, bool) and width > 0
            and isinstance(height, int) and not isinstance(height, bool) and height > 0):
        return width, height
    return None


def _wlr(text: str) -> tuple[DisplayInfo, ...]:
    data = json.loads(text)
    if not isinstance(data, list):
        return ()
    displays = []
    for output in data:
        if not isinstance(output, dict) or output.get("enabled") is not True:
            continue
        name = output.get("name")
        modes = output.get("modes")
        if not isinstance(name, str) or not isinstance(modes, list):
            continue
        current = [m for m in modes if isinstance(m, dict) and m.get("current") is True]
        if len(current) != 1:
            continue
        mode = current[0]
        size = _dimensions(mode.get("width"), mode.get("height"))
        if size:
            refresh = _number(mode.get("refresh"))
            displays.append(DisplayInfo(name, *size, refresh,
                                        output.get("primary") is True, "wlr-randr"))
    return tuple(displays)


def _kscreen(text: str) -> tuple[DisplayInfo, ...]:
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("outputs"), list):
        return ()
    displays = []
    for output in data["outputs"]:
        if (not isinstance(output, dict) or output.get("enabled") is not True
                or output.get("connected") is False):
            continue
        name, modes, current_id = output.get("name"), output.get("modes"), output.get("currentModeId")
        if not isinstance(name, str) or not isinstance(modes, list) or current_id is None:
            continue
        current = [m for m in modes if isinstance(m, dict) and m.get("id") == current_id]
        if len(current) != 1 or not isinstance(current[0].get("size"), dict):
            continue
        mode = current[0]
        size = _dimensions(mode["size"].get("width"), mode["size"].get("height"))
        if size:
            displays.append(DisplayInfo(name, *size, _number(mode.get("refreshRate")),
                                        output.get("primary") is True, "kscreen-doctor"))
    return tuple(displays)


def _xrandr(text: str) -> tuple[DisplayInfo, ...]:
    displays = []
    name = None
    primary = False
    for line in text.splitlines():
        if line and not line[0].isspace():
            match = re.match(r"^(\S+) connected(?:\s+(primary))?(?:\s|$)", line)
            name = match.group(1) if match else None
            primary = bool(match and match.group(2))
            continue
        if name is None:
            continue
        match = re.match(r"\s+(\d+)x(\d+)\s+(.+)$", line)
        if not match:
            continue
        active = re.findall(r"(?<!\S)(\d+(?:\.\d+)?)\*[^\s]*", match.group(3))
        if len(active) == 1:
            size = _dimensions(int(match.group(1)), int(match.group(2)))
            if size:
                displays.append(DisplayInfo(name, *size, float(active[0]), primary, "xrandr"))
                name = None
    return tuple(displays)


def _vulkan(text: str) -> tuple[GPUInfo, ...]:
    devices = []
    for block in re.split(r"(?m)^\s*GPU\d+\s*:\s*$", text)[1:]:
        fields = dict(re.findall(r"(?m)^\s*(deviceName|deviceType|driverName|driverInfo)\s*=\s*(.*?)\s*$", block))
        name = fields.get("deviceName", "").strip()
        if not name:
            continue
        device_type = fields.get("deviceType", "").upper()
        kind = next((kind for token, kind in (("DISCRETE_GPU", "discrete"), ("INTEGRATED_GPU", "integrated"),
                                               ("VIRTUAL_GPU", "virtual"), ("CPU", "cpu"))
                     if token in device_type), "other")
        driver = fields.get("driverName") or fields.get("driverInfo") or "Unknown"
        devices.append(GPUInfo(name, kind, driver))
    return tuple(devices)


def _pci_gpus() -> tuple[GPUInfo, ...]:
    devices: list[GPUInfo] = []
    for path in sorted(_PCI_ROOT.glob("*")):
        try:
            if int((path / "class").read_text().strip(), 16) >> 16 != 0x03:
                continue
            vendor = (path / "vendor").read_text().strip()
            device = (path / "device").read_text().strip()
        except (OSError, ValueError):
            continue
        try:
            driver = (path / "driver").resolve(strict=True).name
        except OSError:
            driver = "unknown"
        devices.append(GPUInfo(f"PCI {path.name} ({vendor}:{device})", "other", driver))
    return tuple(devices)


def detect_hardware() -> HardwareInfo:
    """Observe current physical display modes and available Vulkan devices.

    Display ordering is not a Proton or Doom Runner monitor index. Vulkan
    enumerates available devices, not necessarily the GPU a game will use.
    """
    wayland = bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
    probes = (("wlr-randr", "--json", _wlr), ("kscreen-doctor", "-j", _kscreen)) if wayland else (("xrandr", "--query", _xrandr),)
    displays: tuple[DisplayInfo, ...] = ()
    for executable, argument, parser in probes:
        text = _run(executable, argument)
        if text is not None:
            try:
                displays = parser(text)
            except (ValueError, TypeError):
                continue
            if displays:
                break
    gpus: tuple[GPUInfo, ...] = ()
    text = _run("vulkaninfo", "--summary")
    if text is not None:
        gpus = _vulkan(text)
    if not any(gpu.kind in {"discrete", "integrated"} for gpu in gpus):
        gpus += _pci_gpus()
    return HardwareInfo(
        displays=displays,
        gpus=gpus,
        display_note=("Detected display modes; order does not identify Doom Runner monitors."
                      if displays else "Display detection unavailable or no active displays."),
        gpu_note=("Detected GPU inventory; the active game GPU is not determined."
                  if gpus else "GPU detection unavailable or no devices found."),
    )
