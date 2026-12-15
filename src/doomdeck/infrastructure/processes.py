"""Process inspection and execution helpers."""
from __future__ import annotations

import logging
import os
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path

from doomdeck.domain.models import DoomDeckError

PROC_ROOT = Path("/proc")
# Wine's preloader and loader each remove themselves from argv once a Windows program
# starts (loader/preloader.c and dlls/ntdll/unix/env.c in Wine), so argv[0] is usually the
# Windows image path. They stay in front of it until then.
WINE_LOADERS = frozenset({"wine", "wine64", "wine-preloader", "wine64-preloader"})


def run_command(
    cmd: list[str],
    logger: logging.Logger,
    dry_run: bool = False,
    check: bool = False,
    timeout: int | None = None,
) -> subprocess.CompletedProcess[str]:
    logger.debug("Run command: %s", " ".join(cmd))
    if dry_run:
        return subprocess.CompletedProcess(cmd, 0, "", "")
    result = subprocess.run(cmd, check=False, text=True, capture_output=True, timeout=timeout)
    if check and result.returncode != 0:
        raise DoomDeckError(
            f"Command failed ({result.returncode}): {' '.join(cmd)}\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )
    return result


def parse_cmdline(raw: bytes) -> list[str]:
    """Split a /proc/<pid>/cmdline into argv; arguments end in NUL bytes and may contain spaces."""
    args = raw.rstrip(b"\0")
    return [os.fsdecode(arg) for arg in args.split(b"\0")] if args else []


def program_name(path: str) -> str:
    """Return the lowercased file name of a Linux or Windows program path."""
    return path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()


def command_runs_program(argv: Sequence[str], programs: Iterable[str]) -> bool:
    """Tell whether a process with this argv runs one of the named programs, ignoring its arguments."""
    names = [program_name(arg) for arg in argv]
    while names and names[0] in WINE_LOADERS:
        names.pop(0)
    return bool(names) and names[0] in {program.lower() for program in programs}


def is_process_running(programs: list[str]) -> bool:
    """Tell whether another process runs one of the named programs; False when processes cannot be listed."""
    try:
        entries = list(PROC_ROOT.iterdir())
    except OSError:
        return False
    this_pid = str(os.getpid())
    for entry in entries:
        if not entry.name.isdigit() or entry.name == this_pid:
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:  # The process exited or its command line is not readable.
            continue
        if command_runs_program(parse_cmdline(raw), programs):
            return True
    return False
