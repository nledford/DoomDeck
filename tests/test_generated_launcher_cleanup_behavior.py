"""Recognizing DoomDeck's generated preset launchers and removing the ones no preset uses any more."""
from __future__ import annotations

import json
import logging
import stat
from pathlib import Path

import pytest
from fakes import FIXED_NOW, FakeClock, file_workspace

from doomdeck.application.launchers import (
    is_generated_preset_launcher,
    read_existing_preset_manifest,
    remove_stale_generated_launchers,
    write_launchers_and_manifest,
)
from doomdeck.domain.models import Dirs
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.timestamps import second_stamp

LOGGER_NAME = "doomdeck.test.launchers"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.launchers.workspace")
UZDOOM_LAUNCHER = 'UZDOOM=/x/uzdoom\nIWAD=/x/DOOM2.WAD\nexec "$UZDOOM" -noautoload -iwad "$IWAD"\n'
PROTON_LAUNCHER = "DOOMDECK_WINDOWS_PROTON_PRESET='Vanilla Doom'\n"


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


@pytest.mark.parametrize(
    ("content", "generated"),
    [
        (UZDOOM_LAUNCHER.encode(), True),
        (PROTON_LAUNCHER.encode(), True),
        (b"\xff\xfe" + PROTON_LAUNCHER.encode(), True),
        (b'exec "$UZDOOM" -noautoload -iwad "$IWAD"\n', False),
        (b"UZDOOM=/x/uzdoom\n", False),
        (b'IWAD=/x/DOOM2.WAD\nexec "$UZDOOM" -noautoload -iwad "$IWAD"\n', False),
        (b"UZDOOM=/x/uzdoom\nIWAD=/x/DOOM2.WAD\n", False),
        (UZDOOM_LAUNCHER.lower().encode(), False),
        (PROTON_LAUNCHER.lower().encode(), False),
        (b"#!/bin/sh\necho mine\n", False),
    ],
)
def test_generated_launchers_are_recognized_by_their_content(tmp_path: Path, content: bytes, generated: bool) -> None:
    script = tmp_path / "preset.sh"
    script.write_bytes(content)

    assert is_generated_preset_launcher(script) is generated


def test_unreadable_launcher_is_not_treated_as_generated(tmp_path: Path) -> None:
    (tmp_path / "folder.sh").mkdir()

    assert is_generated_preset_launcher(tmp_path / "folder.sh") is False


def launcher(dirs: Dirs, name: str, content: str) -> Path:
    path = dirs.launchers / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_stale_generated_launchers_are_backed_up_and_removed(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    mine = launcher(dirs, "A_Mine.sh", "#!/bin/sh\necho mine\n")
    kept = launcher(dirs, "Kept.sh", PROTON_LAUNCHER)
    doom_runner = launcher(dirs, "doom-runner.sh", PROTON_LAUNCHER)
    stale = launcher(dirs, "Old_Preset.sh", UZDOOM_LAUNCHER)
    other_type = launcher(dirs, "Old_Preset.txt", UZDOOM_LAUNCHER)

    with caplog.at_level(logging.INFO):
        remove_stale_generated_launchers(dirs, {kept}, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER)

    assert all(path.exists() for path in (mine, kept, doom_runner, other_type))
    assert not stale.exists()
    assert (dirs.backups / f"Old_Preset.sh.{second_stamp(FIXED_NOW)}").read_text(encoding="utf-8") == UZDOOM_LAUNCHER
    assert use_case_messages(caplog) == [f"Remove stale generated launcher: {stale}"]


def test_writing_launchers_removes_stale_ones_and_marks_new_ones_executable(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    stale = launcher(dirs, "Old_Preset.sh", PROTON_LAUNCHER)

    write_launchers_and_manifest(dirs, None, None, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER, clock=FakeClock())

    assert not stale.exists()
    assert stat.S_IMODE((dirs.launchers / "Vanilla_Doom.sh").stat().st_mode) == 0o755


def test_mod_presets_use_the_mod_files_passed_in(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    brutal = tmp_path / "downloads" / "brutal.pk3"
    project_brutality = tmp_path / "downloads" / "pb.pk3"
    brutal.parent.mkdir()
    brutal.write_bytes(b"bd")
    project_brutality.write_bytes(b"pb")

    manifest = write_launchers_and_manifest(
        dirs, brutal, project_brutality, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER, clock=FakeClock()
    )

    files = {preset.name: preset.files for preset in manifest.presets}
    assert files["Brutal Doom"] == (brutal,)
    assert files["Project Brutality"] == (project_brutality,)


@pytest.mark.usefixtures("ascii_locale")
def test_existing_manifest_with_non_ascii_text_is_read_as_utf8_under_any_locale(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    write_launchers_and_manifest(dirs, None, None, file_workspace(dirs.backups, WORKSPACE_LOGGER), LOGGER, clock=FakeClock())
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    document["presets"][0]["notes"] = "Café"
    manifest_path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    manifest = read_existing_preset_manifest(dirs)

    assert manifest is not None
    assert manifest.presets[0].notes == "Café"


def test_rewriting_an_unchanged_manifest_leaves_it_alone_and_says_so(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    workspace = file_workspace(dirs.backups, WORKSPACE_LOGGER)
    write_launchers_and_manifest(dirs, None, None, workspace, LOGGER, clock=FakeClock())

    with caplog.at_level(logging.INFO):
        write_launchers_and_manifest(dirs, None, None, workspace, LOGGER, clock=FakeClock())

    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    assert f"Preset manifest already current: {manifest_path}" in use_case_messages(caplog)


@pytest.mark.usefixtures("ascii_locale")
def test_manifest_with_non_ascii_text_is_rewritten_under_any_locale(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    workspace = file_workspace(dirs.backups, WORKSPACE_LOGGER)
    write_launchers_and_manifest(dirs, None, None, workspace, LOGGER, clock=FakeClock())
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    document["presets"][0]["notes"] = "Café"
    manifest_path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    write_launchers_and_manifest(dirs, None, None, workspace, LOGGER, clock=FakeClock())

    assert "Café" not in manifest_path.read_text(encoding="utf-8")


@pytest.mark.usefixtures("gbk_default_encoding")
def test_launcher_marker_after_non_ascii_text_is_recognized_under_a_multibyte_locale(tmp_path: Path) -> None:
    script = tmp_path / "preset.sh"
    script.write_text("# Doom —DOOMDECK_WINDOWS_PROTON_PRESET='Doom'\n", encoding="utf-8")

    assert is_generated_preset_launcher(script) is True
