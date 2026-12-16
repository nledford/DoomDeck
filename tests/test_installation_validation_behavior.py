from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

import pytest
from fakes import FakeSteamLibrary, make_doomrunner_manifest, make_doomrunner_preset

from doomdeck.application.steam import doomrunner_proton_options_path
from doomdeck.application.validation import InstallationValidator, validate_installation
from doomdeck.domain.device import DeviceProfile
from doomdeck.domain.models import (
    Dirs,
    DoomDeckError,
    SteamInfo,
    ValidationItem,
    ValidationLevel,
)
from doomdeck.domain.paths import build_dirs

PASS, FAIL = ValidationLevel.PASS, ValidationLevel.FAIL
NO_STEAM = SteamInfo(None, None, None, (), None)
LOGGER = logging.getLogger("test")


def run(dirs: Dirs, *, dry_run: bool = False, device: DeviceProfile | None = None) -> list[ValidationItem]:
    return validate_installation(
        dirs,
        NO_STEAM,
        LOGGER,
        dry_run=dry_run,
        steam_library=FakeSteamLibrary(),
        device=device,
        steamos_detector=lambda: (True, "SteamOS test fixture"),
    )


def messages(items: list[ValidationItem]) -> dict[str, ValidationLevel]:
    return {item.message: item.level for item in items}


def has_steam_input_check(items: list[ValidationItem]) -> bool:
    return any(item.message.startswith("DoomDeck Steam Input profile missing") for item in items)


def test_an_installation_without_a_device_profile_is_validated_as_a_steam_deck(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    items = run(dirs)

    assert items[0] == ValidationItem(PASS, "Device profile: deck (legacy installation)")
    assert items[1] == ValidationItem(PASS, "SteamOS test fixture")
    assert has_steam_input_check(items)
    assert f"modern UZDoom autoexec missing: {dirs.uzdoom_config / 'modern' / 'autoexec.cfg'}" in messages(items)
    assert items[-1].message.startswith(f"No backups found yet in {dirs.backups}")


def test_a_valid_preset_manifest_has_its_references_checked(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    preset = make_doomrunner_preset(dirs, "Doom II", "classic")
    dirs.doomrunner_config.mkdir(parents=True)
    manifest = make_doomrunner_manifest(dirs, preset).model_dump(mode="json")
    (dirs.doomrunner_config / "preset-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    assert messages(run(dirs))[f"Preset Doom II references existing iwad: {preset.iwad}"] == FAIL


def test_a_saved_desktop_profile_skips_the_steam_deck_checks(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.configs.mkdir(parents=True)
    (dirs.configs / "device.json").write_text(json.dumps({"mode": "desktop", "evidence": "no Steam Deck DMI"}), encoding="utf-8")

    items = run(dirs)

    assert items[0] == ValidationItem(PASS, "Device profile: desktop (no Steam Deck DMI)")
    assert not has_steam_input_check(items)


def test_a_given_device_profile_wins_over_the_saved_one(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.configs.mkdir(parents=True)
    (dirs.configs / "device.json").write_text("not json", encoding="utf-8")

    items = run(dirs, device=DeviceProfile(mode="handheld", evidence="command line"))

    assert items[0] == ValidationItem(PASS, "Device profile: handheld (command line)")
    assert not has_steam_input_check(items)


@pytest.mark.parametrize("content", ["not json", json.dumps({"mode": "console", "evidence": "x"})])
def test_an_invalid_device_profile_stops_validation(tmp_path: Path, content: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.configs.mkdir(parents=True)
    path = dirs.configs / "device.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(DoomDeckError, match=f"^Invalid device profile: {path}"):
        run(dirs)


@pytest.mark.usefixtures("gbk_default_encoding")
def test_a_device_profile_is_read_as_utf8_under_a_multibyte_locale(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.configs.mkdir(parents=True)
    (dirs.configs / "device.json").write_text(json.dumps({"mode": "desktop", "evidence": "Café —"}, ensure_ascii=False), encoding="utf-8")

    items = run(dirs)

    assert items[0] == ValidationItem(PASS, "Device profile: desktop (Café —)")


def test_saved_graphics_settings_are_listed_last(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.configs.mkdir(parents=True)
    graphics = {
        "version": 1,
        "settings": {"preset": "balanced", "width": 1920, "height": 1080, "fps": 0, "monitor": 1},
        "recommended": "balanced",
        "reason": "discrete GPU",
        "observations": ["GPU: Example"],
    }
    (dirs.configs / "graphics.json").write_text(json.dumps(graphics), encoding="utf-8")

    items = run(dirs)

    assert items[-4:] == [
        ValidationItem(PASS, "Saved graphics: GPU: Example"),
        ValidationItem(PASS, "Saved graphics: Recommended graphics: balanced (discrete GPU)"),
        ValidationItem(PASS, "Saved graphics: Selected graphics: balanced; resolution 1920x1080; FPS uncapped; Doom Runner monitor index 1"),
        ValidationItem(PASS, "Saved graphics: Preserve existing graphics settings"),
    ]


def write_script(dirs: Dirs, text: str) -> Path:
    dirs.launchers.mkdir(parents=True, exist_ok=True)
    script = dirs.launchers / "preset.sh"
    script.write_text(text, encoding="utf-8")
    return script


def test_launcher_shell_syntax_is_checked_with_bash(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    script = write_script(dirs, "#!/bin/sh\nif then\n")

    assert messages(run(dirs))[f"Shell syntax valid for {script}"] == FAIL


def test_valid_launcher_shell_syntax_passes(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    script = write_script(dirs, "#!/bin/sh\nexit 0\n")

    assert messages(run(dirs))[f"Shell syntax valid for {script}"] == PASS


def test_a_dry_run_treats_launcher_syntax_as_valid(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    script = write_script(dirs, "#!/bin/sh\nif then\n")

    assert messages(run(dirs, dry_run=True))[f"Shell syntax valid for {script}"] == PASS


def test_the_launcher_syntax_check_runs_bash_with_a_time_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    script = write_script(dirs, "#!/bin/sh\nexit 0\n")
    runs: list[tuple[list[str], bool, int | None]] = []

    def run_command(cmd: list[str], _logger: logging.Logger, dry_run: bool = False, check: bool = False, timeout: int | None = None) -> subprocess.CompletedProcess[str]:
        runs.append((cmd, dry_run, timeout))
        return subprocess.CompletedProcess(cmd, 1, "", "")

    monkeypatch.setattr("doomdeck.application.validation.run_command", run_command)

    items = run(dirs)

    assert runs == [(["bash", "-n", str(script)], False, 10)]
    assert messages(items)[f"Shell syntax valid for {script}"] == FAIL


def test_a_steam_deck_validator_applies_the_steam_deck_checks_everywhere(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    autoexec = dirs.uzdoom_config / "modern" / "autoexec.cfg"
    autoexec.parent.mkdir(parents=True)
    autoexec.write_text("", encoding="utf-8")
    video = {"video_options": {"resolution_x": 0, "resolution_y": 0}}
    generated = dirs.doomrunner / "options.json"
    generated.parent.mkdir(parents=True)
    generated.write_text(json.dumps(video), encoding="utf-8")
    appid = -1_000_000
    config = tmp_path / "Steam" / "userdata" / "123" / "config"
    config.mkdir(parents=True)
    shortcuts = config / "shortcuts.vdf"
    exe = f'"{dirs.doomrunner / "DoomRunner.exe"}"'
    shortcuts.write_text(json.dumps({"shortcuts": {"0": {"appname": "Doom Runner", "exe": exe, "appid": appid}}}), encoding="utf-8")
    steam = SteamInfo(tmp_path / "Steam", "123", shortcuts, (), None)
    prefix = doomrunner_proton_options_path(steam, appid)
    assert prefix is not None
    prefix.parent.mkdir(parents=True)
    prefix.write_text(json.dumps(video), encoding="utf-8")
    validator = InstallationValidator(
        steamos_detector=lambda: (True, "SteamOS test fixture"),
        shell_syntax_checker=lambda _path: True,
        steam_library=FakeSteamLibrary(),
    )

    found = messages(validator.validate(dirs, steam))

    assert found[f"modern UZDoom Steam Deck keyboard/mouse bindings: {autoexec}"] == FAIL
    assert found[f"Doom Runner generated config uses Steam Deck resolution: {generated}"] == PASS
    assert found[f"Doom Runner Proton-prefix config uses Steam Deck resolution: {prefix}"] == PASS


def test_the_validator_defaults_to_a_steam_deck_and_doom_plus_doom_ii(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    validator = InstallationValidator(
        steamos_detector=lambda: (True, "SteamOS test fixture"),
        shell_syntax_checker=lambda _path: True,
        steam_library=FakeSteamLibrary(),
    )

    items = validator.validate(dirs, NO_STEAM)

    assert messages(items)["Optional Steam DOOM + DOOM II app 2280 not detected"] == PASS
    assert has_steam_input_check(items)
    assert messages(items)[f"Doom Runner generated options missing: {dirs.doomrunner / 'options.json'}"] == FAIL
