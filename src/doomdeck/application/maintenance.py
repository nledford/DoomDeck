"""Backup, clean, and restore workflows for the managed root."""
from __future__ import annotations

import dataclasses
import logging
import shutil
from pathlib import Path

from doomdeck.application.ports import Clock
from doomdeck.application.restore import restore_backup_archive
from doomdeck.domain.models import Dirs, DoomDeckError
from doomdeck.domain.timestamps import unique_stamp
from doomdeck.infrastructure.archives import write_tree_tar_gz


@dataclasses.dataclass(frozen=True)
class BackupPlan:
    dirs: Dirs
    archive: Path

    def render_actions(self) -> list[str]:
        return [f"Create archive {self.archive}", "Exclude nested backup archives to avoid recursion"]


def plan_backup(dirs: Dirs, clock: Clock) -> BackupPlan:
    if not dirs.root.exists():
        raise DoomDeckError(f"Nothing to back up; root does not exist: {dirs.root}")
    return BackupPlan(dirs, dirs.backups / f"doom-deck-backup-{unique_stamp(clock.now())}.tar.gz")


def create_backup(plan: BackupPlan, logger: logging.Logger) -> None:
    write_tree_tar_gz(plan.archive, plan.dirs.root, exclude_dirs=[plan.dirs.backups])
    logger.info("Backup archive written: %s", plan.archive)


@dataclasses.dataclass(frozen=True)
class CleanPlan:
    """Clean the managed root by moving it aside, or by deleting it after an external backup."""

    root: Path
    external_backups: Path
    archive: Path
    moved: Path | None

    def render_actions(self) -> list[str]:
        if self.moved is None:
            return [f"Create external backup archive {self.archive}", f"Permanently delete {self.root}"]
        return [f"Move {self.root} to {self.moved} instead of deleting it"]


def plan_clean(dirs: Dirs, yes_delete: bool, logger: logging.Logger, clock: Clock) -> CleanPlan | None:
    root = dirs.root
    if not root.exists():
        logger.info("Nothing to clean; root does not exist: %s", root)
        return None
    external_backups = root.parent / f"{root.name}.backups"
    archive = external_backups / f"doom-deck-clean-backup-{unique_stamp(clock.now())}.tar.gz"
    moved = None if yes_delete else root.parent / f"{root.name}.removed-{unique_stamp(clock.now())}"
    return CleanPlan(root, external_backups, archive, moved)


def execute_clean(plan: CleanPlan, logger: logging.Logger) -> None:
    plan.external_backups.mkdir(parents=True, exist_ok=True)
    if plan.moved is None:
        write_tree_tar_gz(plan.archive, plan.root, include_root=True)
        shutil.rmtree(plan.root)
        logger.info("Deleted %s after writing backup archive %s", plan.root, plan.archive)
    else:
        shutil.move(str(plan.root), str(plan.moved))
        logger.info("Moved %s -> %s", plan.root, plan.moved)


@dataclasses.dataclass(frozen=True)
class RestorePlan:
    archive: Path
    root: Path
    replaced: Path
    staging: Path
    root_exists: bool

    def render_actions(self) -> list[str]:
        actions = [f"Extract and validate {self.archive} under staging path {self.staging}", f"Activate restored root at {self.root}"]
        if self.root_exists:
            actions.insert(0, f"Move existing {self.root} to {self.replaced}")
        return actions


def plan_restore(dirs: Dirs, archive: Path, clock: Clock) -> RestorePlan:
    if not archive.exists():
        raise DoomDeckError(f"Backup archive does not exist: {archive}")
    root = dirs.root
    return RestorePlan(
        archive=archive,
        root=root,
        replaced=root.parent / f"{root.name}.pre-restore-{unique_stamp(clock.now())}",
        staging=root.parent / f".{root.name}.restore-{unique_stamp(clock.now())}",
        root_exists=root.exists(),
    )


def execute_restore(plan: RestorePlan, logger: logging.Logger) -> None:
    restore_backup_archive(plan.archive, plan.root, plan.replaced, plan.staging, logger)
    logger.info("Restore completed from %s", plan.archive)
