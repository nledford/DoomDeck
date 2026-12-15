from __future__ import annotations

import datetime
import json
import logging
import os

from fakes import FIXED_NOW, FakeClock, RecordingWorkspace, file_workspace

from doomdeck.application.launchers import write_launchers_and_manifest
from doomdeck.domain.paths import build_dirs

A_DAY_LATER = FakeClock(FIXED_NOW + datetime.timedelta(days=1))


def test_rerun_with_no_changes_leaves_the_preset_manifest_untouched(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    write_launchers_and_manifest(dirs, None, None, file_workspace(dirs.backups), logging.getLogger("test"), clock=FakeClock())
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    os.utime(manifest_path, ns=(1_000_000_000, 1_000_000_000))
    before = manifest_path.read_bytes()
    workspace = RecordingWorkspace(file_workspace(dirs.backups))

    write_launchers_and_manifest(dirs, None, None, workspace, logging.getLogger("test"), clock=A_DAY_LATER)

    assert manifest_path.read_bytes() == before
    assert manifest_path.stat().st_mtime_ns == 1_000_000_000
    assert ("write_text", manifest_path) not in workspace.calls
    assert not dirs.backups.exists() or list(dirs.backups.iterdir()) == []


def test_rerun_after_a_preset_change_stamps_the_preset_manifest_with_the_new_time(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    write_launchers_and_manifest(dirs, None, None, file_workspace(dirs.backups), logging.getLogger("test"), clock=FakeClock())
    brutal = dirs.brutal / "brutal-doom.pk3"
    brutal.parent.mkdir(parents=True)
    brutal.write_bytes(b"brutal")

    write_launchers_and_manifest(dirs, brutal, None, file_workspace(dirs.backups), logging.getLogger("test"), clock=A_DAY_LATER)

    written = json.loads((dirs.doomrunner_config / "preset-manifest.json").read_text(encoding="utf-8"))
    assert written["generated_at"] == A_DAY_LATER.now().isoformat(timespec="seconds")
    assert "Brutal Doom" in [preset["name"] for preset in written["presets"]]


def test_generated_launchers_point_to_single_doomrunner_shortcut(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")

    manifest = write_launchers_and_manifest(dirs, None, None, file_workspace(dirs.backups), logging.getLogger("test"), clock=FakeClock())

    assert all("steam_shortcut_name" not in preset.model_dump(mode="json") for preset in manifest.presets)
    assert all("launch_options" not in preset.model_dump(mode="json") for preset in manifest.presets)
    launcher = (dirs.launchers / "Vanilla_Doom.sh").read_text(encoding="utf-8")
    assert "Open the Steam shortcut 'Doom Runner'" in launcher
    assert "DoomDeck - Vanilla Doom" not in launcher


def test_generated_manifest_omits_modded_presets_when_mod_files_are_missing(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")

    manifest = write_launchers_and_manifest(dirs, None, None, file_workspace(dirs.backups), logging.getLogger("test"), clock=FakeClock())

    preset_names = [preset.name for preset in manifest.presets]
    assert preset_names == ["Vanilla Doom", "UZDoom"]
    assert not (dirs.launchers / "Brutal_Doom.sh").exists()
    assert not (dirs.launchers / "Project_Brutality.sh").exists()


def test_generated_manifest_uses_mod_specific_uzdoom_control_profiles(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    brutal = dirs.brutal / "brutal-doom.pk3"
    project_brutality = dirs.project_brutality / "project-brutality.pk3"
    brutal.parent.mkdir(parents=True)
    project_brutality.parent.mkdir(parents=True)
    brutal.write_bytes(b"brutal")
    project_brutality.write_bytes(b"project")

    manifest = write_launchers_and_manifest(dirs, brutal, project_brutality, file_workspace(dirs.backups), logging.getLogger("test"), clock=FakeClock())

    presets = {preset.name: preset for preset in manifest.presets}
    assert presets["Brutal Doom"].autoexec == dirs.uzdoom_config / "brutal" / "autoexec.cfg"
    assert presets["Project Brutality"].autoexec == dirs.uzdoom_config / "project-brutality" / "autoexec.cfg"


def test_generated_launchers_quote_hostile_paths_in_missing_file_messages(tmp_path) -> None:
    import subprocess

    root = tmp_path / "it's \"odd\" $(touch PWNED) `touch PWNED` dir" / "Doom"
    dirs = build_dirs(root)
    dirs.iwads.mkdir(parents=True)
    iwad = dirs.iwads / "DOOM2.WAD"
    iwad.write_bytes(b"iwad")
    brutal = dirs.brutal / "brutal-doom.pk3"
    brutal.parent.mkdir(parents=True)
    brutal.write_bytes(b"brutal")

    write_launchers_and_manifest(dirs, brutal, None, file_workspace(dirs.backups), logging.getLogger("test"), clock=FakeClock())

    launchers = sorted(dirs.launchers.glob("*.sh"))
    assert launchers
    for launcher in launchers:
        subprocess.run(["bash", "-n", str(launcher)], check=True)

    def run(launcher):
        return subprocess.run(["bash", str(launcher)], cwd=tmp_path, capture_output=True, text=True, check=False)

    brutal.unlink()
    result = run(dirs.launchers / "Brutal_Doom.sh")
    assert result.returncode == 2
    assert f"Missing required mod file: {brutal}" in result.stderr

    iwad.unlink()
    result = run(dirs.launchers / "Vanilla_Doom.sh")
    assert result.returncode == 1
    assert f"Missing IWAD: {iwad}" in result.stderr

    assert not list(tmp_path.rglob("PWNED"))
