from __future__ import annotations

import io
import shutil
import tarfile
from pathlib import Path
from typing import Any

from bdd_support import FEATURES_DIR, file_snapshot, managed_dirs, run_cli
from pytest_bdd import given, parsers, scenarios, then, when

from doomdeck import cli

scenarios(str(FEATURES_DIR / "backup_restore.feature"))


def _unsafe_member(content: str, scenario_dir: Path) -> tarfile.TarInfo:
    if content == "a file outside the managed folder":
        return tarfile.TarInfo("Doom/../escaped.txt")
    if content == "an absolute file path":
        return tarfile.TarInfo(str(scenario_dir / "escaped.txt"))
    if content == "a link to a file outside the managed folder":
        member = tarfile.TarInfo("Doom/escaped-link")
        member.type = tarfile.SYMTYPE
        member.linkname = "../escaped.txt"
        return member
    if content == "a different managed folder":
        return tarfile.TarInfo("OtherDoom/iwads/DOOM2.WAD")
    raise AssertionError(f"Unknown unsafe archive content: {content}")


def _paths_outside(scenario_dir: Path, root: Path) -> set[Path]:
    return {path for path in scenario_dir.rglob("*") if path != root and root not in path.parents}


def _managed_files(context: dict[str, Any]) -> dict[Path, bytes]:
    dirs = managed_dirs(context)
    return file_snapshot(dirs.root, exclude=[dirs.logs])


@given(parsers.parse("a backup archive contains {content}"))
def backup_archive_contains(bdd_context: dict[str, Any], content: str) -> None:
    scenario_dir = bdd_context["root"].parent
    archive_path = scenario_dir / "unsafe-backup.tar.gz"
    payload = b"payload"
    with tarfile.open(archive_path, "w:gz") as archive:
        safe = tarfile.TarInfo("Doom/iwads/DOOM2.WAD")
        safe.size = len(payload)
        archive.addfile(safe, io.BytesIO(payload))
        unsafe = _unsafe_member(content, scenario_dir)
        if unsafe.isfile():
            unsafe.size = len(payload)
            archive.addfile(unsafe, io.BytesIO(payload))
        else:
            archive.addfile(unsafe)
    bdd_context["backup_archive"] = archive_path
    bdd_context["managed_files_before"] = _managed_files(bdd_context)
    bdd_context["paths_outside_before"] = _paths_outside(scenario_dir, bdd_context["root"])


@when("the user runs DoomDeck backup")
def user_runs_doomdeck_backup(bdd_context: dict[str, Any]) -> None:
    assert cli.main(["backup", "--root", str(bdd_context["root"])]) == 0
    [archive] = managed_dirs(bdd_context).backups.glob("doom-deck-backup-*.tar.gz")
    bdd_context["backup_archive"] = archive


@when("the user tries to back up with DoomDeck")
def user_tries_doomdeck_backup(bdd_context: dict[str, Any]) -> None:
    run_cli(bdd_context, "backup", "--root", str(bdd_context["root"]))


@when("the user keeps the backup archive elsewhere and deletes the managed folder")
def user_keeps_archive_elsewhere_and_deletes_managed_folder(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"]
    kept = root.parent / bdd_context["backup_archive"].name
    shutil.move(str(bdd_context["backup_archive"]), str(kept))
    shutil.rmtree(root)
    bdd_context["backup_archive"] = kept


@then("no managed folder from before the restore is kept beside it")
def no_managed_folder_before_restore_is_kept(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"]
    assert list(root.parent.glob(f"{root.name}.pre-restore-*")) == []


@when("the user loses their IWAD and changes their UZDoom settings")
def user_loses_iwad_and_changes_settings(bdd_context: dict[str, Any]) -> None:
    dirs = managed_dirs(bdd_context)
    (dirs.iwads / "DOOM2.WAD").unlink()
    (dirs.uzdoom_config / "modern" / "uzdoom.ini").write_text("[GlobalSettings]\nvid_defwidth=640\n", encoding="utf-8")


@then("the managed folder from before the restore is kept beside it")
def managed_folder_before_restore_is_kept(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"]
    [previous] = root.parent.glob(f"{root.name}.pre-restore-*")
    assert not (previous / "iwads" / "DOOM2.WAD").exists()
    assert (previous / "configs" / "uzdoom" / "modern" / "uzdoom.ini").read_text(encoding="utf-8") == (
        "[GlobalSettings]\nvid_defwidth=640\n"
    )


@then(parsers.parse('DoomDeck refuses the backup archive because of "{reason}"'))
def doomdeck_refuses_backup_archive(bdd_context: dict[str, Any], reason: str) -> None:
    assert bdd_context["restore_result"] == 2
    assert reason in bdd_context["restore_errors"]


@then("the managed folder is unchanged")
def managed_folder_is_unchanged(bdd_context: dict[str, Any]) -> None:
    assert _managed_files(bdd_context) == bdd_context["managed_files_before"]


@then("nothing is written outside the managed folder")
def nothing_written_outside_managed_folder(bdd_context: dict[str, Any]) -> None:
    assert _paths_outside(bdd_context["root"].parent, bdd_context["root"]) == bdd_context["paths_outside_before"]
