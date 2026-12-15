from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fakes import FakeClock, dry_run_workspace, file_workspace

from doomdeck.application.doomrunner import (
    DoomRunnerLiveConfigSettings,
    doomrunner_options_paths,
    write_doomrunner_live_config,
)
from doomdeck.application.presets import build_preset_manifest
from doomdeck.application.uzdoom import write_uzdoom_configs
from doomdeck.application.validation import InstallationValidator
from doomdeck.domain.graphics import GraphicsSettings
from doomdeck.domain.models import SteamInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.steam_library import VdfSteamLibrary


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
