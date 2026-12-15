from __future__ import annotations

from typing import Any

import pytest
from bdd_support import FEATURES_DIR, USER_UZDOOM_SETTINGS
from pytest_bdd import given, scenario, scenarios, then, when

from doomdeck import cli

FEATURE = str(FEATURES_DIR / "clean_managed_folder.feature")


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Bug: clean opens its log file inside the managed folder before checking that the folder exists, "
        "so with no managed folder it creates one, writes a backup archive of it, and deletes it"
    ),
)
@scenario(FEATURE, "Clean does nothing when there is no managed folder")
def test_clean_does_nothing_when_there_is_no_managed_folder() -> None:
    pass


scenarios(FEATURE)


def _run_clean(context: dict[str, Any], *args: str) -> None:
    assert cli.main(["clean", "--root", str(context["root"]), *args]) == 0


@given("the user has no managed folder")
def user_has_no_managed_folder(bdd_context: dict[str, Any]) -> None:
    assert not bdd_context["root"].exists()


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


@then("no backup archive is written")
def no_backup_archive_is_written(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"]
    assert list(root.parent.rglob("*.tar.gz")) == []
