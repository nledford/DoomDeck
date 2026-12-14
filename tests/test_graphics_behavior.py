from __future__ import annotations

from pathlib import Path

import pytest

from doomdeck.application import graphics
from doomdeck.cli import build_arg_parser, graphics_request_from_args
from doomdeck.domain.device import DeviceProfile
from doomdeck.domain.graphics import DisplayInfo, GPUInfo, HardwareInfo
from doomdeck.domain.models import DoomDeckError


def args(**values):
    return graphics.GraphicsRequest(**values)


def test_recommends_high_for_single_known_gpu_not_software_renderer() -> None:
    hardware = HardwareInfo(
        displays=(DisplayInfo("DP-3", 3440, 1440, 100.0, True, "wayland"),),
        gpus=(GPUInfo("NVIDIA GeForce RTX 3080 (NVK GA102)", "discrete", "NVK"),
              GPUInfo("llvmpipe", "cpu", "Mesa")),
    )
    preset, reason = graphics.recommend_graphics(DeviceProfile("unknown", "DMI unavailable"), hardware)
    assert preset == "high"
    assert "3080" in reason
    assert any("3440x1440" in item and "100 Hz" in item for item in graphics.describe_hardware(hardware))


def test_ambiguous_gpus_and_deck_are_conservative() -> None:
    hardware = HardwareInfo(gpus=(GPUInfo("NVIDIA GeForce RTX 3080", "discrete", "NVK"), GPUInfo("AMD", "integrated", "Mesa")))
    assert graphics.recommend_graphics(DeviceProfile("unknown", ""), hardware)[0] == "balanced"
    assert graphics.recommend_graphics(DeviceProfile("deck", ""), hardware)[0] == "deck"
    assert graphics.recommend_graphics(DeviceProfile("unknown", ""), HardwareInfo())[0] == "balanced"


def test_high_resolution_or_unknown_display_uses_balanced() -> None:
    gpu = (GPUInfo("NVIDIA GeForce RTX 3080", "discrete", "NVK"),)
    device = DeviceProfile("unknown", "")
    assert graphics.recommend_graphics(device, HardwareInfo(gpus=gpu))[0] == "balanced"
    display = DisplayInfo("DP-1", 7680, 4320, 60.0, True, "wayland")
    assert graphics.recommend_graphics(device, HardwareInfo(displays=(display,), gpus=gpu))[0] == "balanced"


def test_reinstall_preserves_selection_and_redetect_does_not_reapply(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        graphics, "detect_hardware",
        lambda: HardwareInfo(
            displays=(DisplayInfo("DP-3", 3440, 1440, 100.0, True, "wayland"),),
            gpus=(GPUInfo("NVIDIA GeForce RTX 3080", "discrete", "NVK"),),
        ),
    )
    device = DeviceProfile("unknown", "")
    first, apply = graphics.resolve_graphics(args(), tmp_path, device)
    assert first.settings.preset == "high" and apply
    (tmp_path / "graphics.json").write_text(graphics.graphics_state_json(first))
    ini = tmp_path / "uzdoom" / "classic" / "uzdoom.ini"
    ini.parent.mkdir(parents=True)
    ini.touch()
    monkeypatch.setattr(graphics, "detect_hardware", lambda: HardwareInfo())
    same, apply = graphics.resolve_graphics(args(), tmp_path, device)
    assert same == first and not apply
    refreshed, apply = graphics.resolve_graphics(args(redetect=True), tmp_path, device)
    assert refreshed.settings == first.settings and refreshed.recommended == "balanced" and not apply
    changed, apply = graphics.resolve_graphics(args(preset="auto", resolution="3440x1440", fps="100", monitor_index=2), tmp_path, device)
    assert apply and changed.settings.preset == "balanced"
    assert (changed.settings.width, changed.settings.height, changed.settings.fps, changed.settings.monitor) == (3440, 1440, 100, 2)


def test_existing_install_is_not_reconfigured_automatically(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(graphics, "detect_hardware", lambda: HardwareInfo())
    ini = tmp_path / "uzdoom" / "classic" / "uzdoom.ini"
    ini.parent.mkdir(parents=True)
    ini.touch()
    state, apply = graphics.resolve_graphics(args(), tmp_path, DeviceProfile("deck", ""))
    assert state.settings.preset == "custom" and state.recommended == "deck" and not apply


def test_cli_native_and_uncapped_choices_are_persisted(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(graphics, "detect_hardware", lambda: HardwareInfo())
    parsed = build_arg_parser().parse_args([
        "install", "--graphics-preset", "custom", "--resolution", "native", "--fps", "uncapped", "--monitor-index", "0",
    ])
    state, apply = graphics.resolve_graphics(graphics_request_from_args(parsed), tmp_path, DeviceProfile("unknown", ""))
    assert apply
    assert (state.settings.preset, state.settings.width, state.settings.height, state.settings.fps, state.settings.monitor) == (
        "custom", None, None, 0, 0,
    )


@pytest.mark.parametrize("flag,value", [
    ("--resolution", "3440"), ("--resolution", "0x1440"),
    ("--fps", "-10"), ("--fps", "fast"), ("--monitor-index", "-1"),
])
def test_cli_rejects_invalid_graphics_inputs(flag: str, value: str) -> None:
    with pytest.raises(SystemExit):
        build_arg_parser().parse_args(["install", flag, value])


def test_invalid_persisted_graphics_are_reported(tmp_path: Path) -> None:
    (tmp_path / "graphics.json").write_text('{"version": 1, "settings": {}}')
    with pytest.raises(DoomDeckError, match="Invalid graphics settings"):
        graphics.resolve_graphics(args(), tmp_path, DeviceProfile("unknown", ""))
