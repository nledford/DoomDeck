from __future__ import annotations

import logging
import tarfile
from pathlib import Path

import pytest
from fakes import FakeClock

from doomdeck.application.maintenance import (
    create_backup,
    execute_clean,
    execute_restore,
    plan_backup,
    plan_clean,
    plan_restore,
)
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.paths import build_dirs

STAMP = "20260612-120000-123456"
LOGGER_NAME = "doomdeck.test.maintenance"


def logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def managed_root(tmp_path: Path) -> Path:
    root = tmp_path / "Doom"
    (root / "wads").mkdir(parents=True)
    (root / "wads" / "map.wad").write_bytes(b"PWAD")
    return root


def archive_names(archive: Path) -> list[str]:
    with tarfile.open(archive, "r:gz") as opened:
        return sorted(opened.getnames())


def test_backup_plan_names_the_archive_and_the_recursion_guard(tmp_path: Path) -> None:
    dirs = build_dirs(managed_root(tmp_path))

    plan = plan_backup(dirs, FakeClock())

    assert plan.render_actions() == [
        f"Create archive {dirs.backups / f'doom-deck-backup-{STAMP}.tar.gz'}",
        "Exclude nested backup archives to avoid recursion",
    ]


def test_backup_leaves_out_earlier_backups_and_logs_the_archive(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    dirs = build_dirs(managed_root(tmp_path))
    dirs.backups.mkdir(parents=True)
    (dirs.backups / "old.tar.gz").write_bytes(b"old")
    plan = plan_backup(dirs, FakeClock())

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        create_backup(plan, logger())

    assert not any(name.startswith(f"Doom/{dirs.backups.name}/") for name in archive_names(plan.archive))
    assert "Doom/wads/map.wad" in archive_names(plan.archive)
    assert caplog.messages == [f"Backup archive written: {plan.archive}"]


def test_clean_plan_for_missing_root_logs_and_returns_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "Doom"

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        plan = plan_clean(build_dirs(root), False, logger(), FakeClock())

    assert plan is None
    assert caplog.messages == [f"Nothing to clean; root does not exist: {root}"]


def test_clean_without_delete_moves_the_root_aside(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    root = managed_root(tmp_path)
    plan = plan_clean(build_dirs(root), False, logger(), FakeClock())
    assert plan is not None
    moved = tmp_path / f"Doom.removed-{STAMP}"

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        execute_clean(plan, logger())

    assert plan.render_actions() == [f"Move {root} to {moved} instead of deleting it"]
    assert (moved / "wads" / "map.wad").read_bytes() == b"PWAD"
    assert not root.exists()
    assert caplog.messages == [f"Moved {root} -> {moved}"]


def test_clean_with_delete_archives_the_root_into_existing_external_backups(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = managed_root(tmp_path)
    external = tmp_path / "Doom.backups"
    external.mkdir()
    plan = plan_clean(build_dirs(root), True, logger(), FakeClock())
    assert plan is not None
    archive = external / f"doom-deck-clean-backup-{STAMP}.tar.gz"

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        execute_clean(plan, logger())

    assert plan.render_actions() == [f"Create external backup archive {archive}", f"Permanently delete {root}"]
    assert archive_names(archive) == ["Doom", "Doom/wads", "Doom/wads/map.wad"]
    assert not root.exists()
    assert caplog.messages == [f"Deleted {root} after writing backup archive {archive}"]


def test_restore_plan_rejects_a_missing_archive(tmp_path: Path) -> None:
    archive = tmp_path / "missing.tar.gz"

    with pytest.raises(DoomDeckError, match=f"^Backup archive does not exist: {archive}$"):
        plan_restore(build_dirs(tmp_path / "Doom"), archive, FakeClock())


def test_restore_plan_moves_an_existing_root_aside_first(tmp_path: Path) -> None:
    root = managed_root(tmp_path)
    archive = tmp_path / "backup.tar.gz"
    archive.write_bytes(b"")

    plan = plan_restore(build_dirs(root), archive, FakeClock())

    assert plan.render_actions() == [
        f"Move existing {root} to {tmp_path / f'Doom.pre-restore-{STAMP}'}",
        f"Extract and validate {archive} under staging path {tmp_path / f'.Doom.restore-{STAMP}'}",
        f"Activate restored root at {root}",
    ]


def test_restore_plan_without_a_root_only_extracts_and_activates(tmp_path: Path) -> None:
    root = tmp_path / "Doom"
    archive = tmp_path / "backup.tar.gz"
    archive.write_bytes(b"")

    plan = plan_restore(build_dirs(root), archive, FakeClock())

    assert plan.render_actions() == [
        f"Extract and validate {archive} under staging path {tmp_path / f'.Doom.restore-{STAMP}'}",
        f"Activate restored root at {root}",
    ]


def test_restore_round_trips_a_backup_and_logs_completion(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    dirs = build_dirs(managed_root(tmp_path))
    backup = plan_backup(dirs, FakeClock())
    create_backup(backup, logger())
    archive = tmp_path / "saved.tar.gz"
    backup.archive.rename(archive)
    (dirs.root / "wads" / "map.wad").write_bytes(b"changed")
    plan = plan_restore(dirs, archive, FakeClock())

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        execute_restore(plan, logger())

    assert (dirs.root / "wads" / "map.wad").read_bytes() == b"PWAD"
    assert caplog.messages[-1] == f"Restore completed from {archive}"
