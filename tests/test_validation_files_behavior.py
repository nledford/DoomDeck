from __future__ import annotations

from pathlib import Path

import pytest

from doomdeck.application.validation_files import (
    validate_backups,
    validate_environment,
    validate_shell_scripts,
    validate_tool_executables,
)
from doomdeck.domain.models import ValidationItem, ValidationLevel
from doomdeck.domain.paths import build_dirs

PASS, WARN, FAIL = ValidationLevel.PASS, ValidationLevel.WARN, ValidationLevel.FAIL


@pytest.mark.parametrize(
    ("steamos_ok", "message", "level"),
    [
        (True, "SteamOS detected", PASS),
        (True, "Unsupported operating system", PASS),
        (False, "Linux detected, not SteamOS", PASS),
        (False, "linux detected, not SteamOS", WARN),
        (False, "Unsupported operating system", WARN),
    ],
)
def test_environment_check_reports_the_detected_system(tmp_path: Path, steamos_ok: bool, message: str, level: ValidationLevel) -> None:
    items: list[ValidationItem] = []

    validate_environment(items, build_dirs(tmp_path / "Doom"), lambda: (steamos_ok, message))

    assert items[0] == ValidationItem(level, message)


def test_environment_check_reports_each_required_path(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    dirs.docs.mkdir(parents=True)
    items: list[ValidationItem] = []

    validate_environment(items, dirs, lambda: (True, "SteamOS detected"))

    assert items[1:] == [
        ValidationItem(PASS, f"Required path exists: {dirs.root}"),
        ValidationItem(PASS, f"Required path exists: {dirs.iwads}"),
        ValidationItem(FAIL, f"Required path exists: {dirs.launchers}"),
        ValidationItem(FAIL, f"Required path exists: {dirs.configs}"),
        ValidationItem(PASS, f"Required path exists: {dirs.docs}"),
    ]


def test_tool_executables_are_reported_by_presence(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.uzdoom.mkdir(parents=True)
    (dirs.uzdoom / "uzdoom.exe").write_bytes(b"exe")
    items: list[ValidationItem] = []

    validate_tool_executables(items, dirs)

    assert items == [
        ValidationItem(FAIL, f"Windows Doom Runner executable exists: {dirs.doomrunner / 'DoomRunner.exe'}"),
        ValidationItem(PASS, f"Windows UZDoom executable exists: {dirs.uzdoom / 'uzdoom.exe'}"),
    ]


def test_shell_scripts_are_checked_for_shebang_and_syntax_in_name_order(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.launchers.mkdir(parents=True)
    good = dirs.launchers / "b.sh"
    good.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    no_shebang = dirs.launchers / "a.sh"
    no_shebang.write_text("# comment\n#!/bin/sh\n", encoding="utf-8")
    (dirs.launchers / "notes.txt").write_text("#!/bin/sh\n", encoding="utf-8")
    checked: list[Path] = []

    def syntax_checker(path: Path) -> bool:
        checked.append(path)
        return path == good

    items: list[ValidationItem] = []
    validate_shell_scripts(items, dirs, syntax_checker)

    assert checked == [no_shebang, good]
    assert items == [
        ValidationItem(FAIL, f"Shell script has execve-compatible shebang on first line: {no_shebang}"),
        ValidationItem(FAIL, f"Shell syntax valid for {no_shebang}"),
        ValidationItem(PASS, f"Shell script has execve-compatible shebang on first line: {good}"),
        ValidationItem(PASS, f"Shell syntax valid for {good}"),
    ]


@pytest.mark.parametrize("content", [b"", b"#", b" #!/bin/sh\n", b"!#/bin/sh\n"])
def test_a_script_without_a_leading_shebang_fails(tmp_path: Path, content: bytes) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.launchers.mkdir(parents=True)
    script = dirs.launchers / "launch.sh"
    script.write_bytes(content)
    items: list[ValidationItem] = []

    validate_shell_scripts(items, dirs, lambda _path: True)

    assert items[0] == ValidationItem(FAIL, f"Shell script has execve-compatible shebang on first line: {script}")


def test_a_script_with_a_bare_shebang_passes(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.launchers.mkdir(parents=True)
    script = dirs.launchers / "launch.sh"
    script.write_bytes(b"#!")
    items: list[ValidationItem] = []

    validate_shell_scripts(items, dirs, lambda _path: True)

    assert items[0] == ValidationItem(PASS, f"Shell script has execve-compatible shebang on first line: {script}")


def test_an_unreadable_script_fails_the_shebang_check(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    script = dirs.launchers / "folder.sh"
    script.mkdir(parents=True)
    items: list[ValidationItem] = []

    validate_shell_scripts(items, dirs, lambda _path: True)

    assert items[0] == ValidationItem(FAIL, f"Shell script has execve-compatible shebang on first line: {script}")


def test_a_dangling_script_link_is_skipped(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.launchers.mkdir(parents=True)
    (dirs.launchers / "gone.sh").symlink_to(tmp_path / "missing.sh")
    items: list[ValidationItem] = []

    validate_shell_scripts(items, dirs, lambda _path: True)

    assert items == []


def test_missing_backups_are_a_warning(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.backups.mkdir(parents=True)
    items: list[ValidationItem] = []

    validate_backups(items, dirs)

    assert items == [
        ValidationItem(
            WARN,
            f"No backups found yet in {dirs.backups}; this is normal before the first replacement or Steam shortcut update",
        )
    ]


def test_existing_backups_pass(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.backups.mkdir(parents=True)
    (dirs.backups / "shortcuts.vdf.bak").write_bytes(b"")
    items: list[ValidationItem] = []

    validate_backups(items, dirs)

    assert items == [ValidationItem(PASS, f"Backups directory contains backup files: {dirs.backups}")]
