from __future__ import annotations

from typing import Any

import pytest
from bdd_support import FEATURES_DIR, file_snapshot
from fakes import FakeDownloader, FakeReleaseSource
from pytest_bdd import given, parsers, scenarios, then, when

from doomdeck import cli

scenarios(str(FEATURES_DIR / "self_update.feature"))

MASTER_COMMIT = "0123456789abcdef0123456789abcdef01234567"
UPDATE_ARCHIVE_URL = f"https://github.com/nledford/DoomDeck/archive/{MASTER_COMMIT}.tar.gz"


def _install_source(context: dict[str, Any], *, git_checkout: bool) -> None:
    source = context["root"].parent / "doomdeck-source"
    (source / "src" / "doomdeck").mkdir(parents=True)
    (source / "pyproject.toml").write_text("[project]\nname = 'doomdeck'\n", encoding="utf-8")
    if git_checkout:
        (source / ".git").mkdir()
    context["source"] = source
    context["source_files"] = file_snapshot(source)


@given("DoomDeck was installed from a source archive")
def doomdeck_installed_from_source_archive(bdd_context: dict[str, Any]) -> None:
    _install_source(bdd_context, git_checkout=False)


@given("DoomDeck runs from a Git checkout")
def doomdeck_runs_from_git_checkout(bdd_context: dict[str, Any]) -> None:
    _install_source(bdd_context, git_checkout=True)


@given("the DoomDeck master branch is at a known commit")
def master_branch_is_at_known_commit(bdd_context: dict[str, Any]) -> None:
    releases = FakeReleaseSource(commits={("nledford/DoomDeck", "master"): MASTER_COMMIT})
    downloader = FakeDownloader()
    bdd_context["downloader"] = downloader
    bdd_context["monkeypatch"].setattr(cli, "GitHubReleaseSource", lambda *_args: releases)
    bdd_context["monkeypatch"].setattr(cli, "HttpDownloader", lambda *_args, **_kwargs: downloader)


@when(parsers.re(r"the user runs DoomDeck self-update(?P<option>( --check| --dry-run)?)$"))
def user_runs_self_update(bdd_context: dict[str, Any], option: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    bdd_context["self_update_result"] = cli.main(
        ["self-update", "--install-dir", str(bdd_context["source"]), *option.split()]
    )
    bdd_context["self_update_output"] = capsys.readouterr()


@then("DoomDeck shows the installed source and the update archive for that commit")
def doomdeck_shows_source_and_archive(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["self_update_result"] == 0
    lines = bdd_context["self_update_output"].out.splitlines()
    assert f"- Current source: {bdd_context['source']}" in lines
    assert f"- Update archive: {UPDATE_ARCHIVE_URL}" in lines


@then("DoomDeck lists the self-update steps for the update archive for that commit")
def doomdeck_lists_self_update_steps(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["self_update_result"] == 0
    source = bdd_context["source"]
    lines = bdd_context["self_update_output"].out.splitlines()
    assert f"- Download DoomDeck source archive from {UPDATE_ARCHIVE_URL}" in lines
    assert f"- Replace {source} using rollback path {source}.previous" in lines


@then("DoomDeck refuses and tells the user to use git pull")
def doomdeck_refuses_git_checkout(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["self_update_result"] == 2
    assert "Use git pull" in bdd_context["self_update_output"].err


@then("DoomDeck downloads nothing")
def doomdeck_downloads_nothing(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["downloader"].calls == []


@then("the installed DoomDeck source is unchanged")
def installed_source_is_unchanged(bdd_context: dict[str, Any]) -> None:
    source = bdd_context["source"]
    assert file_snapshot(source) == bdd_context["source_files"]
    assert not source.with_name(f"{source.name}.previous").exists()
