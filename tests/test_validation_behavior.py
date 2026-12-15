from __future__ import annotations

import json
import logging
import zipfile
from collections import OrderedDict
from pathlib import Path
from typing import cast

import pytest
from fakes import FakeClock, dry_run_workspace, file_workspace

from doomdeck.application.doomrunner import (
    DoomRunnerLiveConfigSettings,
    doomrunner_options_paths,
    write_doomrunner_live_config,
)
from doomdeck.application.launchers import write_launchers_and_manifest
from doomdeck.application.presets import build_preset_manifest
from doomdeck.application.steam_input import write_managed_steam_input_profile
from doomdeck.application.uzdoom import write_uzdoom_configs
from doomdeck.application.validation import (
    InstallationValidator,
    add_validation_item,
    format_validation_report,
    validate_installation,
    validation_has_failures,
)
from doomdeck.domain.graphics import GraphicsSettings
from doomdeck.domain.models import SteamInfo
from doomdeck.domain.paths import all_managed_dirs, build_dirs
from doomdeck.domain.presets import PresetManifest
from doomdeck.infrastructure.binary_vdf import BKV_STRING, BinaryVDF, BKVValue
from doomdeck.infrastructure.steam_library import VdfSteamLibrary
from doomdeck.infrastructure.steam_shortcuts import (
    empty_shortcuts_root,
    make_shortcut_entry,
    shortcut_entries,
)


def make_executable(path: Path) -> None:
    path.write_text("#!/usr/bin/env sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)


def test_validation_items_use_explicit_levels_and_format_report() -> None:
    report = []

    add_validation_item(report, "PASS", "First check passed")
    add_validation_item(report, "FAIL", "Second check failed")

    assert validation_has_failures(report)
    assert report[0].level == "PASS"
    assert format_validation_report(report) == (
        "\n"
        "Validation report\n"
        "=================\n"
        "[PASS] First check passed\n"
        "[FAIL] Second check failed\n"
    )


def test_wad_validation_accepts_non_doom_game_without_doom_warnings(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "Heretic.Wad").write_bytes(b"game")
    validator = InstallationValidator(steam_library=VdfSteamLibrary(), 
        steamos_detector=lambda: (True, "Linux"), shell_syntax_checker=lambda _path: True,
    )
    items = []

    validator._validate_wads(items, dirs)

    assert any(item.level == "PASS" and "Heretic.Wad" in item.message for item in items)
    assert not any("No IWADs found" in item.message or "Expected common IWAD" in item.message for item in items)


@pytest.mark.parametrize(
    ("expansion", "name", "base"),
    [
        ("HEXDD.WAD", "Hexen: Deathkings of the Dark Citadel", "hexen.wad"),
        ("SVE.WAD", "Strife: Veteran Edition", "strife1.wad"),
    ],
)
def test_validation_explains_missing_expansion_base(tmp_path: Path, expansion: str, name: str, base: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / expansion).touch()
    validator = InstallationValidator(steam_library=VdfSteamLibrary(), 
        steamos_detector=lambda: (True, "Linux"), shell_syntax_checker=lambda _path: True,
    )
    items = []
    validator._validate_wads(items, dirs)
    assert any(item.level == "WARN" and name in item.message and base in item.message for item in items)


def test_installation_validator_uses_injected_environment_check(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    validator = InstallationValidator(steam_library=VdfSteamLibrary(), 
        steamos_detector=lambda: (True, "SteamOS test fixture"),
        shell_syntax_checker=lambda _path: True,
    )

    report = validator.validate(dirs, SteamInfo(None, None, None, (), None))

    messages = {item.message: item.level for item in report}
    assert messages["SteamOS test fixture"] == "PASS"
    assert messages[f"Required path exists: {dirs.root}"] == "FAIL"


@pytest.mark.parametrize(
    ("message", "level"),
    [("Linux detected, not SteamOS", "PASS"), ("Unsupported operating system", "WARN")],
)
def test_validation_environment_accepts_linux_without_steamos(tmp_path: Path, message: str, level: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    validator = InstallationValidator(steam_library=VdfSteamLibrary(), 
        steamos_detector=lambda: (False, message), shell_syntax_checker=lambda _path: True,
    )
    report = validator.validate(dirs, SteamInfo(None, None, None, (), None))
    assert next(item.level for item in report if item.message == message) == level


def test_installation_validator_checks_shell_syntax_through_dependency(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    script_path = dirs.launchers / "example.sh"
    script_path.parent.mkdir(parents=True)
    make_executable(script_path)
    checked_paths: list[Path] = []

    def reject_shell_syntax(path: Path) -> bool:
        checked_paths.append(path)
        return False

    validator = InstallationValidator(steam_library=VdfSteamLibrary(), 
        steamos_detector=lambda: (True, "SteamOS test fixture"),
        shell_syntax_checker=reject_shell_syntax,
    )

    report = validator.validate(dirs, SteamInfo(None, None, None, (), None))

    assert script_path in checked_paths
    messages = {item.message: item.level for item in report}
    assert messages[f"Shell syntax valid for {script_path}"] == "FAIL"


def test_validation_reports_non_object_json_configs_without_crashing(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    live_options_path = doomrunner_options_paths(dirs)[0]
    manifest_path.parent.mkdir(parents=True)
    live_options_path.parent.mkdir(parents=True)
    manifest_path.write_text("[]", encoding="utf-8")
    live_options_path.write_text("[]", encoding="utf-8")

    report = validate_installation(dirs, SteamInfo(None, None, None, (), None), logger, dry_run=False, steam_library=VdfSteamLibrary())

    messages = {item.message for item in report}
    assert f"Preset manifest JSON must be an object: {manifest_path}" in messages
    assert f"Doom Runner generated options JSON must be an object: {live_options_path}" in messages


def test_validation_reports_malformed_preset_manifest_without_crashing(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(
        """
{
  "schema": "doom-deck-setup/preset-manifest/v1",
  "generated_at": "2026-06-12T12:00:00",
  "root": "/tmp/Doom",
  "engine": {},
  "iwad_directory": "/tmp/Doom/iwads",
  "pwad_directory": "/tmp/Doom/pwads",
  "mod_directories": {},
  "presets": {}
}
""",
        encoding="utf-8",
    )

    report = validate_installation(dirs, SteamInfo(None, None, None, (), None), logger, dry_run=False, steam_library=VdfSteamLibrary())

    failures = [item.message for item in report if item.level == "FAIL"]
    assert any("Preset manifest structure is invalid" in failure for failure in failures)
    assert any("Preset manifest presets must be a list" in failure for failure in failures)


def test_validation_reports_directory_valued_json_path_without_crashing(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    manifest_path.mkdir(parents=True)

    report = validate_installation(
        dirs,
        SteamInfo(None, None, None, (), None),
        logging.getLogger("test"),
        dry_run=False,
        steam_library=VdfSteamLibrary(),
    )

    assert any(
        item.level == "FAIL" and f"Preset manifest JSON is not a file: {manifest_path}" in item.message
        for item in report
    )


def test_validation_reports_invalid_utf8_json_without_crashing(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_bytes(b"\xff\xfe")

    report = validate_installation(
        dirs,
        SteamInfo(None, None, None, (), None),
        logging.getLogger("test"),
        dry_run=False,
        steam_library=VdfSteamLibrary(),
    )

    assert any(
        item.level == "FAIL" and f"Preset manifest JSON could not be read: {manifest_path}" in item.message
        for item in report
    )


def test_uzdoom_configs_bind_quicksave_keys_without_direct_stick_click_quickload(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")

    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger)

    for profile in ["classic", "modern", "brutal", "project-brutality"]:
        autoexec = (dirs.uzdoom_config / profile / "autoexec.cfg").read_text(encoding="utf-8").lower()
        assert "bind f6 quicksave" in autoexec
        assert "bind f9 quickload" in autoexec
        assert "bind pad_lthumb quicksave" not in autoexec
        assert "bind pad_rthumb quickload" not in autoexec
        assert "bind e +deck_use_select" in autoexec


@pytest.mark.parametrize("deck", [True, False])
def test_uzdoom_device_display_settings_are_generated_for_all_profiles(tmp_path: Path, deck: bool) -> None:
    dirs = build_dirs(tmp_path / "Doom with spaces")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups), logging.getLogger("test"), deck=deck)

    for profile in ["classic", "modern", "brutal", "project-brutality", "heretic", "hexen", "strife", "chex", "chex3"]:
        ini = (dirs.uzdoom_config / profile / "uzdoom.ini").read_text(encoding="utf-8")
        autoexec = (dirs.uzdoom_config / profile / "autoexec.cfg").read_text(encoding="utf-8")
        # INI syntax stores the Proton path literally, with single backslashes
        # and unquoted spaces (unlike Python/JSON string escaping).
        expected_path = "Z:" + str(dirs.iwads).replace("/", "\\")
        assert f"[IWADSearch.Directories]\nPath={expected_path}\n\n" in ini
        assert "vid_defwidth=" not in ini
        assert "vid_defheight=" not in ini
        assert ("vid_maxfps=60" in ini) is deck
        assert "vid_maxfps " not in autoexec
        assert "vid_defwidth " not in autoexec
        assert "vid_defheight " not in autoexec
        assert "gl_ssao " not in autoexec


@pytest.mark.parametrize("preset", ["deck", "balanced", "high", "custom"])
def test_graphics_presets_are_ini_defaults_only(tmp_path: Path, preset: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups), logging.getLogger("test"), graphics=GraphicsSettings(preset))
    ini = (dirs.uzdoom_config / "classic" / "uzdoom.ini").read_text()
    autoexec = (dirs.uzdoom_config / "classic" / "autoexec.cfg").read_text()
    assert "vid_defwidth=" not in ini and "vid_defheight=" not in ini
    assert ("vid_maxfps=60" in ini) is (preset == "deck")
    assert ("gl_ssao=" in ini) is (preset != "custom")
    assert "gl_ssao " not in autoexec and "vid_maxfps " not in autoexec


def test_existing_configs_are_preserved_and_explicit_apply_is_backed_up(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=GraphicsSettings("deck"))
    ini_path = dirs.uzdoom_config / "classic" / "uzdoom.ini"
    autoexec_path = ini_path.with_name("autoexec.cfg")
    custom_ini = "[IWADSearch.Directories]\nPath=Z:\\games\n[GlobalSettings]\nvid_maxfps=144\nvid_defwidth=1920\nvid_defheight=1080\nsensitivity=4\n[Other]\nvalue=keep\n"
    custom_autoexec = "// personal config\nvid_maxfps 144\nbind x +use\n"
    ini_path.write_text(custom_ini)
    autoexec_path.write_text(custom_autoexec)
    selected = GraphicsSettings("high", width=2560, height=1440, fps=0, monitor=2)
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=selected)
    assert ini_path.read_text() == custom_ini
    assert autoexec_path.read_text() == custom_autoexec

    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=selected, apply_graphics=True)
    applied = ini_path.read_text()
    assert "vid_defwidth=2560\n" in applied and "vid_defheight=1440\n" in applied
    assert "vid_maxfps=0\n" in applied and "vid_maxfps=144" not in applied
    assert "sensitivity=4\n" in applied and "[Other]\nvalue=keep\n" in applied
    assert "Path=Z:\\games\n" in applied
    assert autoexec_path.read_text() == custom_autoexec
    assert any(path.read_text() == custom_ini for path in dirs.backups.glob("classic-uzdoom.ini.*"))

    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=GraphicsSettings("balanced"), apply_graphics=True)
    applied = ini_path.read_text()
    assert "vid_defwidth=" not in applied and "vid_defheight=" not in applied
    assert "vid_maxfps=" not in applied and "sensitivity=4\n" in applied


def test_legacy_autoexec_migration_preserves_user_edits_and_backs_up(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = dirs.uzdoom_config / "classic" / "autoexec.cfg"
    path.parent.mkdir(parents=True)
    original = (
        "// Generated by doomdeck\n// Classic\n"
        "// Steam Deck display, graphics, keyboard/mouse Steam Input, and menu defaults.\n\n"
        "vid_fullscreen true\nvid_defwidth 1920\nvid_defheight 800\n"
        "vid_maxfps 144\nuse_joystick true\n\nbind e +use\nvid_fullscreen true\n"
    )
    path.write_text(original)
    write_uzdoom_configs(dirs, file_workspace(dirs.backups), logging.getLogger("test"), graphics=GraphicsSettings("balanced"))
    migrated = path.read_text()
    assert "vid_defwidth 1920\n" in migrated and "vid_maxfps 144\n" in migrated
    assert "vid_defheight 800\n" not in migrated
    assert migrated.count("vid_fullscreen true\n") == 1
    assert "use_joystick true\n" in migrated and "bind e +use\n" in migrated
    assert any(p.read_text() == original for p in dirs.backups.glob("classic-autoexec.cfg.*"))


def test_graphics_dry_run_does_not_modify_or_back_up(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")
    write_uzdoom_configs(dirs, dry_run_workspace(dirs.backups, logger), logger, graphics=GraphicsSettings("deck"))
    assert not dirs.uzdoom_config.exists()
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=GraphicsSettings("deck"))
    ini = dirs.uzdoom_config / "classic" / "uzdoom.ini"
    original = ini.read_text()
    write_uzdoom_configs(dirs, dry_run_workspace(dirs.backups, logger), logger, graphics=GraphicsSettings("high", fps=144), apply_graphics=True)
    assert ini.read_text() == original
    assert not dirs.backups.exists()


def test_deck_validation_accepts_user_video_settings(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups), logging.getLogger("test"), graphics=GraphicsSettings("custom", 1920, 1080, 144, 2))
    validator = InstallationValidator(steam_library=VdfSteamLibrary(), steamos_detector=lambda: (True, "test"), shell_syntax_checker=lambda _path: True, deck=True)
    items = []
    validator._validate_uzdoom_configs(items, dirs)
    assert not any(item.level == "FAIL" for item in items)


def test_selective_graphics_apply_preserves_unrelated_values(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=GraphicsSettings("deck"))
    ini = dirs.uzdoom_config / "classic" / "uzdoom.ini"
    original = ini.read_text().replace("gl_ssao=0", "gl_ssao=2")
    ini.write_text(original)
    selected = GraphicsSettings("high", 2560, 1440, 144, 2)
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=selected, apply_graphics=True, graphics_fields=set())
    assert ini.read_text() == original
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=selected, apply_graphics=True, graphics_fields={"width", "height"})
    updated = ini.read_text()
    assert "vid_defwidth=2560" in updated and "vid_defheight=1440" in updated
    assert "gl_ssao=2" in updated and "vid_maxfps=60" in updated
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, graphics=selected, apply_graphics=True, graphics_fields={"fps"})
    updated = ini.read_text()
    assert "vid_maxfps=144" in updated and "gl_ssao=2" in updated
    assert "vid_defwidth=2560" in updated


def test_non_deck_validation_accepts_user_display_settings_and_skips_steam_input(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger, deck=False)
    write_doomrunner_live_config(
        dirs, build_preset_manifest(dirs, None, None, FakeClock()), DoomRunnerLiveConfigSettings(deck=False),
        file_workspace(dirs.backups), logger, process_detector=lambda _patterns: False,
    )
    validator = InstallationValidator(steam_library=VdfSteamLibrary(), 
        steamos_detector=lambda: (True, "test"), shell_syntax_checker=lambda _path: True, deck=False,
    )
    steam = SteamInfo(None, None, None, (), None)
    report = validator.validate(dirs, steam)
    assert not any("Steam Input" in item.message for item in report)
    assert any(item.level == "PASS" and "valid resolution settings" in item.message for item in report)

    ini = dirs.uzdoom_config / "classic" / "uzdoom.ini"
    autoexec = dirs.uzdoom_config / "classic" / "autoexec.cfg"
    ini.write_text(ini.read_text(encoding="utf-8") + "vid_defwidth=1920\n", encoding="utf-8")
    autoexec.write_text(autoexec.read_text(encoding="utf-8") + "vid_maxfps 144\n", encoding="utf-8")
    options_path = doomrunner_options_paths(dirs)[0]
    options = json.loads(options_path.read_text(encoding="utf-8"))
    options["video_options"]["resolution_x"] = 1920
    options_path.write_text(json.dumps(options), encoding="utf-8")

    report = validator.validate(dirs, steam)
    assert not any(item.level == "FAIL" and ("display settings" in item.message or "resolution settings" in item.message) for item in report)
    assert any(item.level == "PASS" and "valid resolution settings" in item.message for item in report)


def test_validation_accepts_a_generated_managed_setup(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")

    for directory in all_managed_dirs(dirs):
        directory.mkdir(parents=True, exist_ok=True)

    (dirs.doomrunner / "DoomRunner.exe").write_bytes(b"exe")
    (dirs.uzdoom / "uzdoom.exe").write_bytes(b"exe")
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    (dirs.brutal / "brutal-doom.pk3").write_bytes(b"brutal")
    (dirs.brutal / "brutal-doom.json").write_text("{}", encoding="utf-8")
    with zipfile.ZipFile(dirs.project_brutality / "project-brutality.pk3", "w") as archive:
        archive.writestr("gameinfo.txt", "")
        archive.writestr("zscript.zc", "")
    (dirs.project_brutality / "project-brutality.json").write_text("{}", encoding="utf-8")
    (dirs.backups / "existing-backup").write_text("", encoding="utf-8")

    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger)
    write_managed_steam_input_profile(dirs, file_workspace(dirs.backups, logger), VdfSteamLibrary())
    manifest = write_launchers_and_manifest(
        dirs,
        dirs.brutal / "brutal-doom.pk3",
        dirs.project_brutality / "project-brutality.pk3",
        file_workspace(dirs.backups, logger),
        logger,
        clock=FakeClock(),
    )
    write_doomrunner_live_config(
        dirs,
        manifest,
        DoomRunnerLiveConfigSettings(),
        file_workspace(dirs.backups), logger,
        process_detector=lambda _patterns: False,
    )

    report = validate_installation(
        dirs,
        SteamInfo(None, None, None, (), None),
        logger,
        dry_run=False,
        steam_library=VdfSteamLibrary(),
        steamos_detector=lambda: (True, "SteamOS test fixture"),
    )

    failures = [item.message for item in report if item.level == "FAIL"]
    assert failures == []
    assert any("Preset manifest includes Project Brutality preset" in item.message for item in report)
    assert any("Doom Runner generated config has launchable presets" in item.message for item in report)
    assert any("Project Brutality archive has expected UZDoom root files" in item.message for item in report)


def test_validation_fails_generated_preset_that_references_missing_mod_file(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")

    for directory in all_managed_dirs(dirs):
        directory.mkdir(parents=True, exist_ok=True)
    (dirs.doomrunner / "DoomRunner.exe").write_bytes(b"exe")
    (dirs.uzdoom / "uzdoom.exe").write_bytes(b"exe")
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    write_uzdoom_configs(dirs, file_workspace(dirs.backups, logger), logger)
    write_managed_steam_input_profile(dirs, file_workspace(dirs.backups, logger), VdfSteamLibrary())
    manifest_data = {
        "schema": "doom-deck-setup/preset-manifest/v1",
        "generated_at": "2026-06-12T12:00:00",
        "warning": "Generated",
        "root": str(dirs.root),
        "engine": {
            "name": "UZDoom",
            "executable": str(dirs.uzdoom / "uzdoom.exe"),
            "family": "UZDoom/ZDoom",
            "config_directory": str(dirs.uzdoom_config),
            "data_directory": str(dirs.root),
        },
        "iwad_directory": str(dirs.iwads),
        "pwad_directory": str(dirs.pwads),
        "mod_directories": {"brutal_doom": str(dirs.brutal)},
        "presets": [
            {
                "name": "Brutal Doom",
                "category": "Brutal Doom",
                "engine": "UZDoom",
                "iwad": str(dirs.iwads / "DOOM2.WAD"),
                "files": [str(dirs.brutal / "brutal-doom.pk3")],
                "config": str(dirs.uzdoom_config / "modern" / "uzdoom.ini"),
                "autoexec": str(dirs.uzdoom_config / "modern" / "autoexec.cfg"),
                "launcher": str(dirs.launchers / "Brutal_Doom.sh"),
            }
        ],
    }
    (dirs.doomrunner_config / "preset-manifest.json").write_text(json.dumps(manifest_data), encoding="utf-8")
    write_doomrunner_live_config(
        dirs,
        PresetManifest.from_json_object(manifest_data),
        DoomRunnerLiveConfigSettings(),
        file_workspace(dirs.backups), logger,
        process_detector=lambda _patterns: False,
    )

    report = validate_installation(dirs, SteamInfo(None, None, None, (), None), logger, dry_run=False, steam_library=VdfSteamLibrary())

    failures = [item.message for item in report if item.level == "FAIL"]
    assert any(f"Preset Brutal Doom mod file reference: {dirs.brutal / 'brutal-doom.pk3'}" == failure for failure in failures)
    assert any("Doom Runner generated config resolves UZDoom launch paths for presets" in failure for failure in failures)


def test_validation_reports_extra_doomdeck_steam_shortcuts(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    shortcuts_path = tmp_path / "Steam" / "userdata" / "123" / "config" / "shortcuts.vdf"
    shortcuts_path.parent.mkdir(parents=True)
    root = empty_shortcuts_root()
    shortcuts = shortcut_entries(root)
    shortcuts["0"] = make_shortcut_entry("Doom Runner", dirs.doomrunner / "DoomRunner.exe", dirs.doomrunner, tags=["Doom"])
    shortcuts["1"] = make_shortcut_entry(
        "DoomDeck - Project Brutality",
        dirs.uzdoom / "uzdoom.exe",
        dirs.uzdoom,
        tags=["Doom"],
        launch_options="-iwad DOOM2.WAD",
    )
    shortcuts_path.write_bytes(BinaryVDF.dumps(root))
    validator = InstallationValidator(steam_library=VdfSteamLibrary(), 
        steamos_detector=lambda: (True, "SteamOS test fixture"),
        shell_syntax_checker=lambda _path: True,
    )

    report = validator.validate(dirs, SteamInfo(tmp_path / "Steam", "123", shortcuts_path, (), None))

    messages = {item.message: item.level for item in report}
    assert messages["Exactly one Steam shortcut exists for Windows Doom Runner with expected executable path"] == "PASS"
    assert messages["No extra DoomDeck preset Steam shortcuts remain: DoomDeck - Project Brutality"] == "FAIL"


def test_validation_fails_when_doom_runner_shortcut_appid_is_malformed(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    shortcuts_path = tmp_path / "Steam" / "userdata" / "123" / "config" / "shortcuts.vdf"
    shortcuts_path.parent.mkdir(parents=True)
    root = empty_shortcuts_root()
    entry = make_shortcut_entry("Doom Runner", dirs.doomrunner / "DoomRunner.exe", dirs.doomrunner, tags=["Doom"])
    cast(OrderedDict[str, BKVValue], entry.value)["appid"] = BKVValue(BKV_STRING, "not-a-number")
    shortcut_entries(root)["0"] = entry
    shortcuts_path.write_bytes(BinaryVDF.dumps(root))
    validator = InstallationValidator(
        steam_library=VdfSteamLibrary(),
        steamos_detector=lambda: (True, "SteamOS test fixture"),
        shell_syntax_checker=lambda _path: True,
    )

    report = validator.validate(dirs, SteamInfo(tmp_path / "Steam", "123", shortcuts_path, (), None))

    messages = {item.message: item.level for item in report}
    malformed = f"Could not parse shortcuts.vdf: Steam shortcut 'Doom Runner' in {shortcuts_path} has a malformed appid: 'not-a-number'"
    assert messages[malformed] == "FAIL"
    assert "Exactly one Steam shortcut exists for Windows Doom Runner with expected executable path" not in messages
    assert "Steam shortcut appid is available for Doom Runner Proton mapping" not in messages


def test_validation_rejects_quickload_tokens_outside_r5_activator(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")
    profile = write_managed_steam_input_profile(dirs, file_workspace(dirs.backups, logger), VdfSteamLibrary())
    text = profile.read_text(encoding="utf-8").replace('"Long_Press"', '"Full_Press"', 1)
    profile.write_text(
        text + '\n"decoy" { "Long_Press" "long_press_time" "1500" "binding" "key_press F9" }\n',
        encoding="utf-8",
    )

    report = validate_installation(
        dirs,
        SteamInfo(None, None, None, (), None),
        logger,
        dry_run=False,
        steam_library=VdfSteamLibrary(),
    )

    quickload_items = [item for item in report if "quick load requires long press" in item.message]
    assert len(quickload_items) == 1
    assert quickload_items[0].level == "FAIL"


def test_validation_rejects_duplicate_quickload_block_outside_switches_group(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    logger = logging.getLogger("test")
    profile = write_managed_steam_input_profile(dirs, file_workspace(dirs.backups, logger), VdfSteamLibrary())
    text = profile.read_text(encoding="utf-8")
    marker_start = text.index('"button_back_right"')
    block_start = text.index("{", marker_start)
    depth = 0
    block_end = block_start
    for block_end in range(block_start, len(text)):
        depth += (text[block_end] == "{") - (text[block_end] == "}")
        if depth == 0:
            break
    valid_block = text[marker_start : block_end + 1]
    unsafe_profile = text.replace('"Long_Press"', '"Full_Press"', 1)
    profile.write_text(valid_block + "\n" + unsafe_profile, encoding="utf-8")

    report = validate_installation(
        dirs,
        SteamInfo(None, None, None, (), None),
        logger,
        dry_run=False,
        steam_library=VdfSteamLibrary(),
    )

    quickload_items = [item for item in report if "quick load requires long press" in item.message]
    assert len(quickload_items) == 1
    assert quickload_items[0].level == "FAIL"
