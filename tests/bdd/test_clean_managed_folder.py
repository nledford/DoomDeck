from __future__ import annotations

from typing import Any

from bdd_support import FEATURES_DIR, USER_UZDOOM_SETTINGS, run_cli
from pytest_bdd import scenarios, then, when

scenarios(str(FEATURES_DIR / "clean_managed_folder.feature"))


def _run_clean(context: dict[str, Any], *args: str) -> None:
    run_cli(context, "clean", "--root", str(context["root"]), *args)
    assert context["exit_code"] == 0


@when("the user runs DoomDeck clean")
def user_runs_doomdeck_clean(bdd_context: dict[str, Any]) -> None:
    _run_clean(bdd_context)


@when("the user runs DoomDeck clean with --yes-delete")
def user_runs_doomdeck_clean_yes_delete(bdd_context: dict[str, Any]) -> None:
    _run_clean(bdd_context, "--yes-delete")


@then("the managed folder is gone from its usual place")
def managed_folder_is_gone(bdd_context: dict[str, Any]) -> None:
    assert not bdd_context["root"].exists()


@then("the managed folder is kept beside it with the user's IWAD and UZDoom settings")
def managed_folder_is_kept_beside_it(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"]
    [moved] = root.parent.glob(f"{root.name}.removed-*")
    assert (moved / "iwads" / "DOOM2.WAD").read_bytes() == b"user iwad"
    assert (moved / "configs" / "uzdoom" / "modern" / "uzdoom.ini").read_text(encoding="utf-8") == USER_UZDOOM_SETTINGS


@then("no copy of the managed folder is kept beside it")
def no_copy_of_managed_folder_is_kept(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"]
    assert list(root.parent.glob(f"{root.name}.removed-*")) == []


@then("a backup archive of the managed folder is kept outside it")
def backup_archive_is_kept_outside(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"]
    [archive] = (root.parent / f"{root.name}.backups").glob("doom-deck-clean-backup-*.tar.gz")
    bdd_context["backup_archive"] = archive
