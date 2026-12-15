from __future__ import annotations

import logging
import shutil
import subprocess
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fakes import file_workspace

from doomdeck.application.doomrunner import (
    ProcessDetector,
    ensure_doomrunner_not_running,
)
from doomdeck.application.steam import (
    SteamShortcutSettings,
    add_or_update_doomrunner_shortcut,
)
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure import processes
from doomdeck.infrastructure.steam_library import VdfSteamLibrary

# Wine and Proton rewrite a Windows process's command line in place: the preloader and
# the loader each remove themselves from argv, so /proc/<pid>/cmdline starts with the
# Windows image path (Wine loader/preloader.c set_process_name, dlls/ntdll/unix/env.c rebuild_argv).
DOOM_RUNNER_PROCESSES = [
    ["Z:\\home\\u\\Games\\Doom\\doomrunner\\DoomRunner.exe"],
    ["C:\\Program Files\\Doom Runner\\DoomRunner.exe", "--some-option"],
    ["z:\\home\\u\\games\\doom\\doomrunner\\doomrunner.exe"],
    ["wine", "Z:\\home\\u\\Doom\\doomrunner\\DoomRunner.exe"],
    [
        "/home/u/.local/share/Steam/steamapps/common/Proton 9.0/files/bin/wine64-preloader",
        "/home/u/.local/share/Steam/steamapps/common/Proton 9.0/files/bin/wine64",
        "C:\\Doom\\DoomRunner.exe",
    ],
    ["/opt/doomrunner/DoomRunner"],
]
NOT_DOOM_RUNNER_PROCESSES = [
    ["grep", "DoomRunner.exe"],
    ["grep DoomRunner.exe"],
    ["vim", "/home/u/Doom/DoomRunner Setup.txt"],
    ["/home/u/.local/share/Steam/ubuntu12_32/steam", "-applaunch", "Z:\\Doom\\DoomRunner.exe"],
    ["wine", "notepad.exe", "Z:\\home\\u\\Doom\\doomrunner\\DoomRunner.exe"],
    ["/opt/doomrunner/DoomRunnerHelper"],
    [],
]
STEAM_CLIENT_PROCESSES = [
    ["/home/u/.local/share/Steam/ubuntu12_32/steam", "-srt-logger-opened"],
    ["/home/u/.local/share/Steam/ubuntu12_64/steamwebhelper", "-lang=en_US", "--type=renderer"],
]
NOT_STEAM_CLIENT_PROCESSES = [
    ["grep", "steam"],
    ["python3", "/home/u/.local/share/Steam/steamapps/common/tool.py"],
    ["/usr/bin/doomdeck", "install", "--steam-root", "/home/u/.local/share/Steam"],
    ["Z:\\home\\u\\Games\\Doom\\doomrunner\\DoomRunner.exe", "-steam"],
]


def detector_over(process_table: list[list[str]]) -> ProcessDetector:
    return lambda programs: any(processes.command_runs_program(argv, programs) for argv in process_table)


@pytest.mark.parametrize("argv", DOOM_RUNNER_PROCESSES)
def test_doom_runner_check_detects_doom_runner_processes(argv: list[str]) -> None:
    with pytest.raises(DoomDeckError, match="Doom Runner appears to be running"):
        ensure_doomrunner_not_running(detector_over([argv]))


@pytest.mark.parametrize("argv", NOT_DOOM_RUNNER_PROCESSES)
def test_doom_runner_check_ignores_processes_that_only_mention_doom_runner(argv: list[str]) -> None:
    ensure_doomrunner_not_running(detector_over([argv]))


def _update_shortcut(tmp_path: Path, process_detector: ProcessDetector) -> Path:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.backups.mkdir(parents=True)
    shortcuts_path = tmp_path / "Steam" / "userdata" / "123" / "config" / "shortcuts.vdf"
    logger = logging.getLogger("test")
    add_or_update_doomrunner_shortcut(
        shortcuts_path,
        dirs,
        SteamShortcutSettings(dry_run=False),
        file_workspace(dirs.backups, logger),
        VdfSteamLibrary(),
        logger,
        process_detector=process_detector,
    )
    return shortcuts_path


@pytest.mark.parametrize("argv", STEAM_CLIENT_PROCESSES)
def test_steam_shortcut_update_detects_steam_client_processes(tmp_path: Path, argv: list[str]) -> None:
    with pytest.raises(DoomDeckError, match="Steam appears to be running"):
        _update_shortcut(tmp_path, detector_over([argv]))


@pytest.mark.parametrize("argv", NOT_STEAM_CLIENT_PROCESSES)
def test_steam_shortcut_update_ignores_processes_that_only_mention_steam(tmp_path: Path, argv: list[str]) -> None:
    assert _update_shortcut(tmp_path, detector_over([argv])).is_file()


@pytest.mark.parametrize(
    ("raw", "argv"),
    [
        (b"/usr/bin/vim\0/home/u/Doom/DoomRunner Setup.txt\0", ["/usr/bin/vim", "/home/u/Doom/DoomRunner Setup.txt"]),
        # Wine pads the end of the rewritten command line with NUL bytes.
        (b"Z:\\home\\u\\My Games\\DoomRunner.exe\0--flag\0\0\0\0", ["Z:\\home\\u\\My Games\\DoomRunner.exe", "--flag"]),
        (b"", []),
    ],
)
def test_process_command_lines_split_on_nul_bytes(raw: bytes, argv: list[str]) -> None:
    assert processes.parse_cmdline(raw) == argv


@contextmanager
def _running(argv: list[str]) -> Generator[None, None, None]:
    """Run `tail -f /dev/null` with the given argv, which tail ignores apart from its file argument."""
    tail = shutil.which("tail")
    assert tail is not None
    process = subprocess.Popen(argv, executable=tail, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield
    finally:
        process.kill()
        process.wait()


def test_is_process_running_ignores_a_process_whose_arguments_name_the_program(tmp_path: Path) -> None:
    program = f"DoomDeckProbe-{uuid.uuid4().hex}.exe"
    watched = tmp_path / program
    watched.write_text("", encoding="utf-8")

    with _running(["tail", "-f", str(watched)]):
        assert processes.is_process_running([program]) is False


def test_is_process_running_detects_a_program_by_its_windows_image_path() -> None:
    program = f"DoomDeckProbe-{uuid.uuid4().hex}.exe"

    with _running([f"Z:\\home\\u\\Doom Games\\{program}", "-f", "/dev/null"]):
        assert processes.is_process_running([program.upper()]) is True
