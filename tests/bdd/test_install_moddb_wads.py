from __future__ import annotations

import io
import json
import logging
import zipfile
from typing import Any

from bdd_support import FEATURES_DIR
from bdd_support import managed_dirs as _dirs
from bdd_support import steam_shortcuts_path as _shortcuts_path
from fakes import (
    FakeDownloader,
    FakeModDBSource,
    FakeReleaseSource,
)
from pytest_bdd import given, scenarios, then, when

from doomdeck import cli
from doomdeck.application.mod_resolution import UpstreamSources
from doomdeck.domain.downloads import ModDBDownload
from doomdeck.domain.paths import all_managed_dirs

scenarios(str(FEATURES_DIR / "install_moddb_wads.feature"))


@given("the user has an existing DoomDeck managed folder")
def user_has_existing_managed_folder(bdd_context: dict[str, Any]) -> None:
    for directory in all_managed_dirs(_dirs(bdd_context)):
        directory.mkdir(parents=True, exist_ok=True)


@given("a ModDB archive contains a playable WAD and documentation")
def moddb_archive_contains_wad_and_docs(bdd_context: dict[str, Any]) -> None:
    archive_path = bdd_context["root"].parent / "dtwid.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("dtwid/dtwid.wad", b"wad bytes")
        archive.writestr("dtwid/docs/readme.txt", "documentation")
    bdd_context["moddb_archive"] = archive_path


@given("the user only wants to add PWAD content")
def user_only_wants_to_add_pwad_content(bdd_context: dict[str, Any]) -> None:
    bdd_context["discover_steam_called"] = False
    bdd_context["steam_shortcut_called"] = False


DTWID_PAGE_URL = "https://www.moddb.com/games/doom/addons/dtwid"


DTWID_MIRROR_URL = "https://www.moddb.com/downloads/mirror/1/dtwid.zip"


def _use_fake_moddb_sources(bdd_context: dict[str, Any], archive_bytes: bytes) -> None:
    selected = ModDBDownload("DTWID", DTWID_PAGE_URL, "dtwid.zip", DTWID_MIRROR_URL, "", "")

    def fake_upstream_sources(_logger: logging.Logger, dry_run: bool) -> UpstreamSources:
        return UpstreamSources(
            downloader=FakeDownloader({DTWID_MIRROR_URL: archive_bytes}, dry_run=dry_run),
            releases=FakeReleaseSource(),
            moddb=FakeModDBSource(wads={DTWID_PAGE_URL: selected}),
        )

    bdd_context["monkeypatch"].setattr(cli, "build_upstream_sources", fake_upstream_sources)


@when("the user runs DoomDeck install-wads for that archive")
def user_runs_install_wads_for_archive(bdd_context: dict[str, Any]) -> None:
    _use_fake_moddb_sources(bdd_context, bdd_context["moddb_archive"].read_bytes())
    result = cli.main(["install-wads", "--root", str(bdd_context["root"]), "--steam-root", str(bdd_context["steam_root"]), DTWID_PAGE_URL])
    bdd_context["install_wads_result"] = result
    assert result == 0


@when("the user runs DoomDeck install-wads")
def user_runs_install_wads(bdd_context: dict[str, Any]) -> None:
    def fake_discover_steam(*_args: object, **_kwargs: object) -> None:
        bdd_context["discover_steam_called"] = True

    def fake_shortcut_update(*_args: object, **_kwargs: object) -> int:
        bdd_context["steam_shortcut_called"] = True
        return 0

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as payload:
        payload.writestr("dtwid/dtwid.wad", b"wad bytes")
    _use_fake_moddb_sources(bdd_context, archive.getvalue())
    bdd_context["monkeypatch"].setattr(cli, "discover_steam", fake_discover_steam)
    bdd_context["monkeypatch"].setattr("doomdeck.application.install.add_or_update_doomrunner_shortcut", fake_shortcut_update)
    result = cli.main(["install-wads", "--root", str(bdd_context["root"]), "--steam-root", str(bdd_context["steam_root"]), DTWID_PAGE_URL])
    bdd_context["install_wads_result"] = result
    assert result == 0


@then("the playable WAD is installed in the PWAD folder")
def playable_wad_is_installed(bdd_context: dict[str, Any]) -> None:
    assert (_dirs(bdd_context).pwads / "DTWID.WAD").read_bytes() == b"wad bytes"


@then("documentation files are not installed as playable content")
def docs_are_not_installed_as_content(bdd_context: dict[str, Any]) -> None:
    assert not (_dirs(bdd_context).pwads / "README.TXT").exists()


@then("DoomRunner content groups are refreshed")
def doomrunner_content_groups_are_refreshed(bdd_context: dict[str, Any]) -> None:
    content_groups_path = _dirs(bdd_context).doomrunner_config / "content-groups.json"
    content_groups = json.loads(content_groups_path.read_text(encoding="utf-8"))
    assert content_groups["schema"] == "doom-deck-setup/content-groups/v1"
    map_groups = content_groups["content_groups"]["map_packs"]
    items = [item for group in map_groups for item in group["items"]]
    assert any(item["path"].endswith("DTWID.WAD") for item in items)


@then("DoomDeck does not require Steam app discovery")
def doomdeck_does_not_require_steam_discovery(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["discover_steam_called"] is False


@then("DoomDeck does not add or update Steam shortcuts")
def doomdeck_does_not_update_steam_shortcuts(bdd_context: dict[str, Any]) -> None:
    assert bdd_context["steam_shortcut_called"] is False
    assert not _shortcuts_path(bdd_context).exists()
