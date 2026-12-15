"""Validation of required paths, tool executables, launcher scripts and backups."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from doomdeck.application.validation_items import add_validation_item
from doomdeck.domain.models import Dirs, ValidationItem

SteamOSDetector = Callable[[], tuple[bool, str]]
ShellSyntaxChecker = Callable[[Path], bool]


def script_has_execve_shebang(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(2) == b"#!"
    except OSError:
        return False


def validate_environment(items: list[ValidationItem], dirs: Dirs, steamos_detector: SteamOSDetector) -> None:
    steamos_ok, steamos_msg = steamos_detector()
    add_validation_item(items, "PASS" if steamos_ok or steamos_msg.startswith("Linux detected,") else "WARN", steamos_msg)

    for path in [dirs.root, dirs.iwads, dirs.launchers, dirs.configs, dirs.docs]:
        add_validation_item(items, "PASS" if path.exists() else "FAIL", f"Required path exists: {path}")


def validate_tool_executables(items: list[ValidationItem], dirs: Dirs) -> None:
    doomrunner_app = dirs.doomrunner / "DoomRunner.exe"
    uzdoom_app = dirs.uzdoom / "uzdoom.exe"
    for label, path in [
        ("Windows Doom Runner executable", doomrunner_app),
        ("Windows UZDoom executable", uzdoom_app),
    ]:
        exists = path.exists()
        add_validation_item(items, "PASS" if exists else "FAIL", f"{label} exists: {path}")


def validate_shell_scripts(items: list[ValidationItem], dirs: Dirs, shell_syntax_checker: ShellSyntaxChecker) -> None:
    shell_scripts = sorted(dirs.launchers.glob("*.sh"))
    seen_scripts: set[Path] = set()
    for script in shell_scripts:
        if script in seen_scripts:
            continue
        seen_scripts.add(script)
        if script.exists():
            shebang_ok = script_has_execve_shebang(script)
            add_validation_item(
                items,
                "PASS" if shebang_ok else "FAIL",
                f"Shell script has execve-compatible shebang on first line: {script}",
            )
            syntax_ok = shell_syntax_checker(script)
            add_validation_item(items, "PASS" if syntax_ok else "FAIL", f"Shell syntax valid for {script}")


def validate_backups(items: list[ValidationItem], dirs: Dirs) -> None:
    if not any(dirs.backups.glob("*")):
        add_validation_item(items, "WARN", f"No backups found yet in {dirs.backups}; this is normal before the first replacement or Steam shortcut update")
    else:
        add_validation_item(items, "PASS", f"Backups directory contains backup files: {dirs.backups}")
