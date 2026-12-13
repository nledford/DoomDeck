import json
import sys

import pytest

from doomdeck.domain.graphics import DisplayInfo, GPUInfo
from doomdeck.infrastructure import hardware


@pytest.fixture
def probes(monkeypatch, tmp_path):
    responses = {}
    calls = []

    def run(*command):
        calls.append(command)
        return responses.get(command)

    monkeypatch.setattr(hardware, "_run", run)
    monkeypatch.setattr(hardware, "_PCI_ROOT", tmp_path / "pci")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
    return responses, calls


def test_wayland_uses_physical_current_mode_not_xwayland(probes, monkeypatch):
    responses, calls = probes
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    responses[("wlr-randr", "--json")] = json.dumps([
        {"name": "DP-1", "enabled": True, "modes": [
            {"width": 3440, "height": 1440, "refresh": 100.0, "current": True},
            {"width": 1920, "height": 1080, "refresh": 60.0, "preferred": True},
        ]},
        {"name": "HDMI-A-1", "enabled": False, "modes": [
            {"width": 1920, "height": 1080, "refresh": 60.0, "current": True}]},
        {"name": "DP-2", "enabled": True, "modes": [
            {"width": 1920, "height": 1080, "current": True},
            {"width": 1280, "height": 720, "current": True}]},
    ])
    result = hardware.detect_hardware()
    assert result.displays == (DisplayInfo("DP-1", 3440, 1440, 100.0, False, "wlr-randr"),)
    assert ("xrandr", "--query") not in calls
    assert ("kscreen-doctor", "-j") not in calls


def test_wayland_falls_back_to_kscreen_without_xrandr(probes, monkeypatch):
    responses, calls = probes
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    responses[("wlr-randr", "--json")] = "not json"
    responses[("kscreen-doctor", "-j")] = json.dumps({"outputs": [
        {"name": "DP-1", "enabled": True, "connected": True, "primary": True,
         "currentModeId": "2", "modes": [
             {"id": "1", "size": {"width": 1920, "height": 1080}, "refreshRate": 60},
             {"id": "2", "size": {"width": 3440, "height": 1440}, "refreshRate": 100}]},
        {"name": "DP-2", "enabled": True, "connected": False, "currentModeId": "1", "modes": []},
    ]})
    result = hardware.detect_hardware()
    assert result.displays == (DisplayInfo("DP-1", 3440, 1440, 100.0, True, "kscreen-doctor"),)
    assert ("xrandr", "--query") not in calls


def test_x11_only_reports_active_mode(probes):
    responses, _ = probes
    responses[("xrandr", "--query")] = """Screen 0: minimum 8 x 8, current 3440 x 1440
DP-1 connected primary 3440x1440+0+0 (normal left inverted right x axis y axis)
   3440x1440    100.00*+  59.97
   1920x1080     60.00
HDMI-1 connected (normal left inverted right x axis y axis)
   1920x1080     60.00+
DP-2 disconnected (normal left inverted right x axis y axis)
"""
    assert hardware.detect_hardware().displays == (
        DisplayInfo("DP-1", 3440, 1440, 100.0, True, "xrandr"),)


def test_vulkan_multiple_devices_include_software_without_active_claim(probes):
    responses, _ = probes
    responses[("vulkaninfo", "--summary")] = """Devices:
GPU0:
    deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU
    deviceName = NVIDIA GeForce RTX 4080
    driverName = NVIDIA proprietary
GPU1:
    deviceType = PHYSICAL_DEVICE_TYPE_CPU
    deviceName = llvmpipe (LLVM 17.0.0, 256 bits)
    driverName = llvmpipe
GPU2:
    deviceType = PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU
    deviceName = AMD Radeon Graphics
    driverInfo = Mesa 24.0
GPU3:
    deviceType = PHYSICAL_DEVICE_TYPE_VIRTUAL_GPU
    deviceName = Virtual GPU
"""
    result = hardware.detect_hardware()
    assert result.gpus == (
        GPUInfo("NVIDIA GeForce RTX 4080", "discrete", "NVIDIA proprietary"),
        GPUInfo("llvmpipe (LLVM 17.0.0, 256 bits)", "cpu", "llvmpipe"),
        GPUInfo("AMD Radeon Graphics", "integrated", "Mesa 24.0"),
        GPUInfo("Virtual GPU", "virtual", "Unknown"),
    )
    assert "not determined" in result.gpu_note


def test_unavailable_and_malformed_probes_are_independent(probes, monkeypatch):
    responses, _ = probes
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    responses[("wlr-randr", "--json")] = '{"unexpected": true}'
    responses[("kscreen-doctor", "-j")] = "{broken"
    responses[("vulkaninfo", "--summary")] = "GPU0:\n deviceType = CPU\n"
    result = hardware.detect_hardware()
    assert result.displays == ()
    assert result.gpus == ()
    assert "unavailable" in result.display_note.lower()
    assert "unavailable" in result.gpu_note.lower()


def test_pci_inventory_used_if_vulkan_unavailable(probes, tmp_path):
    pci = tmp_path / "pci" / "0000:09:00.0"
    pci.mkdir(parents=True)
    (pci / "class").write_text("0x030000")
    (pci / "vendor").write_text("0x10de")
    (pci / "device").write_text("0x2206")
    driver = tmp_path / "drivers" / "nouveau"
    driver.mkdir(parents=True)
    (pci / "driver").symlink_to(driver, target_is_directory=True)

    result = hardware.detect_hardware()
    assert result.gpus == (GPUInfo("PCI 0000:09:00.0 (0x10de:0x2206)", "other", "nouveau"),)
    assert "active game GPU is not determined" in result.gpu_note


def test_probe_timeout_and_bounded_output(monkeypatch):
    monkeypatch.setattr(hardware, "_TIMEOUT", 0.1)
    monkeypatch.setattr(hardware, "_MAX_OUTPUT", 128)
    assert hardware._run(sys.executable, "-c", "import time; time.sleep(10)") is None
    assert hardware._run(sys.executable, "-c", "print('x' * 1024)") is None
    assert hardware._run("doomdeck-nonexistent-hardware-probe") is None
