from __future__ import annotations

import io
import logging
import shutil
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest

from doomdeck.application.restore import restore_backup_archive
from doomdeck.domain.models import DoomDeckError


def write_backup(path: Path, root_name: str, content: bytes = b"restored") -> None:
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo(f"{root_name}/restored.txt")
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content))


def test_restore_extracts_to_staging_before_replacing_active_root(tmp_path: Path) -> None:
    root = tmp_path / "Doom"
    root.mkdir()
    (root / "existing.txt").write_text("old", encoding="utf-8")
    archive = tmp_path / "backup.tar.gz"
    write_backup(archive, root.name)
    replaced = tmp_path / "Doom.pre-restore"
    staging = tmp_path / ".Doom.restore"

    restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert (root / "restored.txt").read_bytes() == b"restored"
    assert (replaced / "existing.txt").read_text(encoding="utf-8") == "old"
    assert not staging.exists()


def test_restore_extraction_failure_leaves_active_root_unchanged(tmp_path: Path) -> None:
    root = tmp_path / "Doom"
    root.mkdir()
    marker = root / "existing.txt"
    marker.write_text("keep", encoding="utf-8")
    archive = tmp_path / "backup.tar.gz"
    write_backup(archive, root.name)
    replaced = tmp_path / "Doom.pre-restore"
    staging = tmp_path / ".Doom.restore"

    def fail_after_partial_extract(_archive, destination, **_kwargs):
        partial = destination / root.name
        partial.mkdir(parents=True)
        (partial / "partial.txt").write_text("partial", encoding="utf-8")
        raise OSError("disk full")

    with (
        patch("doomdeck.application.restore.safe_extract_tar", side_effect=fail_after_partial_extract),
        pytest.raises(DoomDeckError, match="Failed to extract backup archive"),
    ):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert marker.read_text(encoding="utf-8") == "keep"
    assert not replaced.exists()
    assert not staging.exists()


def test_restore_activation_failure_rolls_back_active_root(tmp_path: Path) -> None:
    root = tmp_path / "Doom"
    root.mkdir()
    marker = root / "existing.txt"
    marker.write_text("keep", encoding="utf-8")
    archive = tmp_path / "backup.tar.gz"
    write_backup(archive, root.name)
    replaced = tmp_path / "Doom.pre-restore"
    staging = tmp_path / ".Doom.restore"
    real_move = shutil.move
    move_count = 0

    def fail_new_root_move(source, destination):
        nonlocal move_count
        move_count += 1
        if move_count == 2:
            raise OSError("activation failed")
        return real_move(source, destination)

    with (
        patch("doomdeck.application.restore.shutil.move", side_effect=fail_new_root_move),
        pytest.raises(DoomDeckError, match="Failed to activate restored backup"),
    ):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert marker.read_text(encoding="utf-8") == "keep"
    assert not replaced.exists()
    assert not staging.exists()


def test_restore_rejects_existing_replacement_path_before_touching_active_root(tmp_path: Path) -> None:
    root = tmp_path / "Doom"
    root.mkdir()
    marker = root / "existing.txt"
    marker.write_text("keep", encoding="utf-8")
    archive = tmp_path / "backup.tar.gz"
    write_backup(archive, root.name)
    replaced = tmp_path / "Doom.pre-restore"
    replaced.mkdir()
    staging = tmp_path / ".Doom.restore"

    with pytest.raises(DoomDeckError, match="replacement path already exists"):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert marker.read_text(encoding="utf-8") == "keep"
    assert replaced.is_dir()
    assert not staging.exists()


def restore_paths(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    root = tmp_path / "Doom"
    archive = tmp_path / "backup.tar.gz"
    write_backup(archive, root.name)
    return archive, root, tmp_path / "Doom.pre-restore", tmp_path / ".Doom.restore"


def test_restore_rejects_existing_staging_directory_before_touching_active_root(tmp_path: Path) -> None:
    archive, root, replaced, staging = restore_paths(tmp_path)
    root.mkdir()
    (root / "existing.txt").write_text("keep", encoding="utf-8")
    staging.mkdir()

    with pytest.raises(DoomDeckError, match=f"^Restore staging path already exists: {staging}$"):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert (root / "existing.txt").read_text(encoding="utf-8") == "keep"
    assert staging.is_dir()


def test_restore_creates_missing_parents_of_the_staging_directory(tmp_path: Path) -> None:
    archive, root, replaced, _staging = restore_paths(tmp_path)
    staging = tmp_path / "missing" / ".Doom.restore"

    restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert (root / "restored.txt").read_bytes() == b"restored"
    assert not staging.exists()


def test_restore_rejects_an_uncompressed_tar_backup(tmp_path: Path) -> None:
    archive, root, replaced, staging = restore_paths(tmp_path)
    with tarfile.open(archive, "w") as plain:
        member = tarfile.TarInfo(f"{root.name}/restored.txt")
        plain.addfile(member, io.BytesIO(b""))

    with pytest.raises(DoomDeckError, match="Failed to extract backup archive"):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert not root.exists()


def test_restore_rejects_a_backup_without_the_expected_root(tmp_path: Path) -> None:
    archive, root, replaced, staging = restore_paths(tmp_path)
    with tarfile.open(archive, "w:gz"):
        pass

    with pytest.raises(
        DoomDeckError, match=f"^Restored backup did not create the expected root: {staging / root.name}$"
    ):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert not root.exists()
    assert not staging.exists()


def test_restore_logs_the_archive_it_activated(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    archive, root, replaced, staging = restore_paths(tmp_path)

    with caplog.at_level(logging.INFO, logger="test"):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert caplog.messages == [f"Restore activated from {archive}"]


def test_restore_activation_failure_without_previous_root_reports_activation(tmp_path: Path) -> None:
    archive, root, replaced, staging = restore_paths(tmp_path)

    with (
        patch("doomdeck.application.restore.shutil.move", side_effect=OSError("activation failed")),
        pytest.raises(DoomDeckError, match=f"^Failed to activate restored backup at {root}$"),
    ):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert not root.exists()
    assert not staging.exists()


@pytest.mark.parametrize("partial_kind", ["directory", "file"])
def test_restore_activation_failure_removes_partial_root_before_rollback(tmp_path: Path, partial_kind: str) -> None:
    archive, root, replaced, staging = restore_paths(tmp_path)
    root.mkdir()
    (root / "existing.txt").write_text("keep", encoding="utf-8")
    real_move = shutil.move

    def leave_partial_root(source, destination):
        if Path(source) == staging / root.name:
            if partial_kind == "directory":
                Path(destination).mkdir()
                (Path(destination) / "partial.txt").write_text("partial", encoding="utf-8")
            else:
                Path(destination).write_text("partial", encoding="utf-8")
            raise OSError("activation failed")
        return real_move(source, destination)

    with (
        patch("doomdeck.application.restore.shutil.move", side_effect=leave_partial_root),
        pytest.raises(DoomDeckError, match=f"^Failed to activate restored backup at {root}$"),
    ):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert sorted(path.name for path in root.iterdir()) == ["existing.txt"]
    assert not replaced.exists()


def test_restore_reports_where_the_previous_root_remains_when_rollback_fails(tmp_path: Path) -> None:
    archive, root, replaced, staging = restore_paths(tmp_path)
    root.mkdir()
    (root / "existing.txt").write_text("keep", encoding="utf-8")
    real_move = shutil.move

    def fail_after_moving_previous_root(source, destination):
        if Path(source) == root:
            return real_move(source, destination)
        raise OSError("move failed")

    with (
        patch("doomdeck.application.restore.shutil.move", side_effect=fail_after_moving_previous_root),
        pytest.raises(
            DoomDeckError,
            match=f"^Failed to activate restored backup and rollback failed; previous root remains at {replaced}$",
        ),
    ):
        restore_backup_archive(archive, root, replaced, staging, logging.getLogger("test"))

    assert (replaced / "existing.txt").read_text(encoding="utf-8") == "keep"
