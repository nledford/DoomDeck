"""install-wads refreshes every Doom Runner view of the content that a full install wrote."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from fakes import (
    TEST_LOGGER,
    FakeDownloader,
    FakeModDBSource,
    FakeReleaseSource,
    dry_run_workspace,
    file_workspace,
)

from doomdeck import cli
from doomdeck.application.install import run_install_wads
from doomdeck.application.mod_resolution import UpstreamSources
from doomdeck.application.steam_discovery import (
    SteamDiscoverySettings,
    discover_steam_user,
)
from doomdeck.domain.downloads import ModDBDownload
from doomdeck.domain.graphics import HardwareInfo
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.paths import build_dirs
from doomdeck.infrastructure.binary_vdf import BinaryVDF
from doomdeck.infrastructure.steam_library import VdfSteamLibrary
from doomdeck.infrastructure.steam_shortcuts import empty_shortcuts_root

STEAM_USER_ID = "123"
NEW_MAPS_PAGE_URL = "https://www.moddb.com/games/doom/addons/new-maps"
NEW_MAPS_MIRROR_URL = "https://www.moddb.com/downloads/mirror/1/new-maps.zip"


def _new_maps_archive() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("new-maps/newmaps.wad", b"PWAD synthetic new maps")
    return buffer.getvalue()


def _sources(*, dry_run: bool = False) -> UpstreamSources:
    return UpstreamSources(
        downloader=FakeDownloader({NEW_MAPS_MIRROR_URL: _new_maps_archive()}, dry_run=dry_run),
        releases=FakeReleaseSource(),
        moddb=FakeModDBSource(
            wads={
                NEW_MAPS_PAGE_URL: ModDBDownload(
                    "New Maps", NEW_MAPS_PAGE_URL, "new-maps.zip", NEW_MAPS_MIRROR_URL, "", ""
                )
            }
        ),
    )


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Run a full install against a temporary Steam root and return (managed root, Steam root)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    monkeypatch.setattr("doomdeck.application.graphics.detect_hardware", lambda: HardwareInfo())
    monkeypatch.setattr(cli, "detect_steamos", lambda: (True, "SteamOS test fixture"))
    sources = _sources()
    monkeypatch.setattr(cli, "build_upstream_sources", lambda *_args: sources)

    root = tmp_path / "Doom"
    steam_root = tmp_path / "Steam"
    shortcuts = steam_root / "userdata" / STEAM_USER_ID / "config" / "shortcuts.vdf"
    shortcuts.parent.mkdir(parents=True)
    shortcuts.write_bytes(BinaryVDF.dumps(empty_shortcuts_root()))
    app_base = steam_root / "steamapps" / "common" / "DOOM + DOOM II" / "rerelease" / "base"
    app_base.mkdir(parents=True)
    (app_base / "doom2.wad").write_bytes(b"IWAD synthetic doom2")
    (steam_root / "steamapps" / "appmanifest_2280.acf").write_text(
        '"AppState"\n{\n    "appid" "2280"\n    "installdir" "DOOM + DOOM II"\n}\n', encoding="utf-8"
    )
    dirs = build_dirs(root)
    dirs.doomrunner.mkdir(parents=True)
    dirs.uzdoom.mkdir(parents=True)
    (dirs.doomrunner / "DoomRunner.exe").write_bytes(b"doomrunner")
    (dirs.uzdoom / "uzdoom.exe").write_bytes(b"uzdoom")
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "brutal-doom.pk3").write_bytes(b"PK3 synthetic brutal doom")
    (inputs / "project-brutality.pk3").write_bytes(b"PK3 synthetic project brutality")

    assert cli.main([
        "install", *_steam_args(root, steam_root), "--device", "deck", "--skip-downloads",
        "--brutal-doom-file", str(inputs / "brutal-doom.pk3"),
        "--project-brutality-file", str(inputs / "project-brutality.pk3"),
        "--allow-steam-running",
    ]) == 0
    return root, steam_root


def _steam_args(root: Path, steam_root: Path) -> list[str]:
    return ["--root", str(root), "--steam-root", str(steam_root), "--steam-user-id", STEAM_USER_ID]


def _proton_options(steam_root: Path) -> Path:
    (options,) = (steam_root / "steamapps" / "compatdata").glob(
        "*/pfx/drive_c/users/steamuser/AppData/Roaming/DoomRunner/options.json"
    )
    return options


def _map_pack_paths(options: Path) -> list[str]:
    groups = json.loads(options.read_text(encoding="utf-8"))["content_groups"]["map_packs"]
    return [str(item["path"]) for group in groups for item in group["items"]]


def test_install_wads_lists_new_map_pack_in_proton_options_and_setup_guide(installed: tuple[Path, Path]) -> None:
    root, steam_root = installed
    proton_options = _proton_options(steam_root)
    assert not any(path.endswith("NEWMAPS.WAD") for path in _map_pack_paths(proton_options))

    assert cli.main(["install-wads", *_steam_args(root, steam_root), NEW_MAPS_PAGE_URL]) == 0

    assert any(path.endswith("NEWMAPS.WAD") for path in _map_pack_paths(proton_options))
    setup_guide = (build_dirs(root).docs / "DOOM_RUNNER_SETUP.md").read_text(encoding="utf-8")
    assert "NEWMAPS.WAD" in setup_guide


@pytest.mark.parametrize("dry_run", [False, True])
def test_install_wads_refuses_to_rewrite_proton_options_while_doomrunner_runs(
    installed: tuple[Path, Path], dry_run: bool
) -> None:
    root, steam_root = installed
    dirs = build_dirs(root)
    proton_options = _proton_options(steam_root)
    before = proton_options.read_bytes()
    workspace = (dry_run_workspace if dry_run else file_workspace)(dirs.backups)

    with pytest.raises(DoomDeckError, match="Doom Runner appears to be running"):
        run_install_wads(
            dirs,
            [NEW_MAPS_PAGE_URL],
            workspace,
            TEST_LOGGER,
            sources=_sources(dry_run=dry_run),
            steam=discover_steam_user(SteamDiscoverySettings(str(steam_root), STEAM_USER_ID), TEST_LOGGER),
            steam_library=VdfSteamLibrary(),
            dry_run=dry_run,
            force_download=False,
            process_detector=lambda _patterns: True,
        )

    assert proton_options.read_bytes() == before
