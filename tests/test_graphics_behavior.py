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


RTX_3080 = GPUInfo("NVIDIA GeForce RTX 3080", "discrete", "NVK")


def _display(width: int, height: int, name: str = "DP-1") -> DisplayInfo:
    return DisplayInfo(name, width, height, 60.0, False, "wayland")


@pytest.mark.parametrize(
    ("hardware", "expected"),
    [
        (HardwareInfo(), ("balanced", "Rendering GPU is unknown or ambiguous; using conservative defaults")),
        (
            HardwareInfo(gpus=(GPUInfo("AMD Radeon 780M", "integrated", "Mesa"),)),
            ("balanced", "Conservative recommendation for observed GPU: AMD Radeon 780M"),
        ),
        (
            HardwareInfo(displays=(_display(2560, 1440),), gpus=(GPUInfo("AMD Radeon RX 7900 XTX", "discrete", "Mesa"),)),
            ("balanced", "Conservative recommendation for observed GPU: AMD Radeon RX 7900 XTX"),
        ),
        (
            HardwareInfo(displays=(_display(3440, 1440, "DP-1"), _display(3840, 2160, "DP-2")), gpus=(RTX_3080,)),
            ("high", "Known GPU NVIDIA GeForce RTX 3080 and observed display up to 3840x2160; actual Proton GPU may differ"),
        ),
        (
            HardwareInfo(displays=(_display(1920, 1080, "DP-1"), _display(3841, 2160, "DP-2")), gpus=(RTX_3080,)),
            ("balanced", "3841x2160 exceeds the conservative High recommendation"),
        ),
    ],
)
def test_recommendation_and_reason_follow_the_observed_gpu_and_largest_display(
    hardware: HardwareInfo, expected: tuple[str, str],
) -> None:
    assert graphics.recommend_graphics(DeviceProfile("unknown", ""), hardware) == expected


def test_hardware_description_lists_each_display_and_gpu() -> None:
    hardware = HardwareInfo(
        displays=(
            DisplayInfo("eDP-1", 1280, 800, None, False, "drm"),
            DisplayInfo("DP-3", 3440, 1440, 143.5, True, "wayland"),
        ),
        gpus=(GPUInfo("AMD Custom GPU 0405", "integrated", ""), GPUInfo("NVIDIA GeForce RTX 3080", "discrete", "NVK")),
    )

    assert graphics.describe_hardware(hardware) == (
        "Display eDP-1: 1280x800 [drm]",
        "Display DP-3: 3440x1440 at 143.5 Hz (primary) [wayland]",
        "GPU: AMD Custom GPU 0405 (integrated; driver unknown)",
        "GPU: NVIDIA GeForce RTX 3080 (discrete; NVK)",
        "Detected displays and GPUs may differ from the monitor and GPU Steam/Proton uses",
    )


def _existing_install(config_dir: Path, profile: str = "classic") -> None:
    ini = config_dir / "uzdoom" / profile / "uzdoom.ini"
    ini.parent.mkdir(parents=True)
    ini.touch()


def test_existing_modern_profile_alone_keeps_the_install_custom(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(graphics, "detect_hardware", lambda: HardwareInfo())
    _existing_install(tmp_path, "modern")

    state, apply = graphics.resolve_graphics(args(), tmp_path, DeviceProfile("unknown", ""))

    assert (state.settings.preset, apply) == ("custom", False)


@pytest.mark.parametrize("request_values", [{"resolution": "1920x1080"}, {"fps": "60"}, {"monitor_index": 1}, {"reapply": True}])
def test_any_single_graphics_choice_applies_to_an_existing_install(tmp_path: Path, monkeypatch, request_values: dict[str, object]) -> None:
    monkeypatch.setattr(graphics, "detect_hardware", lambda: HardwareInfo())
    _existing_install(tmp_path)

    _state, apply = graphics.resolve_graphics(args(**request_values), tmp_path, DeviceProfile("unknown", ""))

    assert apply is True


@pytest.mark.parametrize(
    ("request_values", "settings", "expected"),
    [
        ({"preset": "high"}, graphics.GraphicsSettings("high"), (None, None)),
        ({}, graphics.GraphicsSettings("balanced"), (set(), set())),
        ({"resolution": "1920x1080"}, graphics.GraphicsSettings("balanced"), ({"width", "height"}, {"width", "height"})),
        ({"fps": "60"}, graphics.GraphicsSettings("balanced"), ({"fps"}, set())),
        ({"monitor_index": 1}, graphics.GraphicsSettings("balanced"), (set(), {"monitor"})),
        (
            {"reapply": True},
            graphics.GraphicsSettings("custom", 1920, 1080, 60, 1),
            ({"width", "height", "fps"}, {"width", "height", "monitor"}),
        ),
        ({"reapply": True}, graphics.GraphicsSettings("custom"), (set(), set())),
    ],
)
def test_apply_fields_name_only_the_settings_the_user_chose(
    request_values: dict[str, object], settings: graphics.GraphicsSettings, expected: tuple[set[str] | None, set[str] | None],
) -> None:
    assert graphics.graphics_apply_fields(args(**request_values), settings) == expected


def test_graphics_state_file_is_indented_json() -> None:
    state = graphics.GraphicsState(graphics.GraphicsSettings("custom", 1920, 1080, 60, 1), "balanced", "Conservative", ("GPU: Example",))

    assert graphics.graphics_state_json(state) == (
        '{\n  "version": 1,\n  "settings": {\n    "preset": "custom",\n    "width": 1920,\n    "height": 1080,\n'
        '    "fps": 60,\n    "monitor": 1\n  },\n  "recommended": "balanced",\n  "reason": "Conservative",\n'
        '  "observations": [\n    "GPU: Example"\n  ]\n}\n'
    )


@pytest.mark.parametrize(
    ("settings", "selected"),
    [
        (graphics.GraphicsSettings("custom", 1920, 1080, 0, 2), "custom; resolution 1920x1080; FPS uncapped; Doom Runner monitor index 2"),
        (graphics.GraphicsSettings("high", fps=1), "high; resolution native / game default; FPS 1; Doom Runner monitor index 0"),
        (graphics.GraphicsSettings("balanced", fps=60), "balanced; resolution native / game default; FPS 60; Doom Runner monitor index 0"),
        (graphics.GraphicsSettings("deck"), "deck; resolution native / game default; FPS preset default; Doom Runner monitor index 0"),
    ],
)
def test_graphics_plan_describes_the_selection(settings: graphics.GraphicsSettings, selected: str) -> None:
    state = graphics.GraphicsState(settings, "balanced", "Conservative", ("GPU: Example",))

    assert graphics.graphics_plan(state, apply=False) == [
        "GPU: Example",
        "Recommended graphics: balanced (Conservative)",
        f"Selected graphics: {selected}",
        "Preserve existing graphics settings",
    ]
