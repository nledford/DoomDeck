"""A whole `install` run against port fakes: downloads, managed files, Steam files, and what it reports."""
from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import logging
import time
import zipfile
from pathlib import Path

import pytest
from fakes import (
    FakeClock,
    FakeDownloader,
    FakeModDBSource,
    FakeReleaseSource,
    FakeSteamLibrary,
    dry_run_workspace,
    file_workspace,
)

from doomdeck.application.doomrunner import doomrunner_options_paths
from doomdeck.application.graphics import GraphicsRequest
from doomdeck.application.install import InstallEnvironment, InstallRequest, run_install
from doomdeck.application.mod_resolution import (
    PROJECT_BRUTALITY_REPO,
    ModRequest,
    UpstreamSources,
)
from doomdeck.domain.device import DeviceProfile
from doomdeck.domain.downloads import ReleaseAsset
from doomdeck.domain.graphics import GraphicsSettings, GraphicsState
from doomdeck.domain.models import Dirs, DoomDeckError, SteamInfo
from doomdeck.domain.mods import BRUTAL_DOOM_MODDB_URL
from doomdeck.domain.paths import build_dirs

LOGGER_NAME = "doomdeck.test.install_run"
LOGGER = logging.getLogger(LOGGER_NAME)
WORKSPACE_LOGGER = logging.getLogger("doomdeck.test.install_run.workspace")
DOOMRUNNER_URL = "https://github.com/Youda008/DoomRunner/releases/download/v1/DoomRunner.zip"
UZDOOM_URL = "https://github.com/UZDoom/UZDoom/releases/download/v1/uzdoom.zip"
BRUTAL_URL = "https://example.com/brutal.pk3"
PROJECT_BRUTALITY_URL = "https://example.com/pb.pk3"
DECK = DeviceProfile("deck", "test evidence")
DESKTOP = DeviceProfile("desktop", "test evidence")


def app_zip(exe: str, content: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(exe, content)
    return buffer.getvalue()


DOWNLOADS = {
    DOOMRUNNER_URL: app_zip("DoomRunner.exe", b"doomrunner"),
    UZDOOM_URL: app_zip("uzdoom.exe", b"uzdoom"),
    BRUTAL_URL: b"brutal",
    PROJECT_BRUTALITY_URL: b"project brutality",
}


def release(name: str, url: str) -> ReleaseAsset:
    return ReleaseAsset(name, url, len(DOWNLOADS[url]), "v1", hashlib.sha256(DOWNLOADS[url]).hexdigest())


RELEASES = FakeReleaseSource(
    windows={
        "Youda008/DoomRunner": release("DoomRunner.zip", DOOMRUNNER_URL),
        "UZDoom/UZDoom": release("uzdoom.zip", UZDOOM_URL),
    }
)


def install_request(**changes: object) -> InstallRequest:
    request = InstallRequest(
        dry_run=False,
        skip_downloads=False,
        force_download=False,
        doomrunner_asset_url=None,
        uzdoom_asset_url=None,
        game_dirs=(),
        graphics=GraphicsRequest(),
        brutal_doom=ModRequest(url=BRUTAL_URL),
        project_brutality=ModRequest(url=PROJECT_BRUTALITY_URL),
        skip_steam_shortcut=False,
        skip_doomrunner_live_config=False,
        allow_steam_running=False,
        shutdown_steam=False,
        proton_compat_tool="proton_10",
        experimental_doomrunner_config=False,
    )
    return dataclasses.replace(request, **changes)


def scenario_steam(tmp_path: Path) -> SteamInfo:
    root = tmp_path / "Steam"
    app = root / "steamapps" / "common" / "DOOM + DOOM II"
    (app / "rerelease" / "base").mkdir(parents=True)
    (app / "rerelease" / "base" / "doom2.wad").write_bytes(b"iwad")
    shortcuts = root / "userdata" / "123" / "config" / "shortcuts.vdf"
    shortcuts.parent.mkdir(parents=True)
    return SteamInfo(root, "123", shortcuts, (root,), app)


def install_environment(tmp_path: Path, **changes: object) -> InstallEnvironment:
    environment = InstallEnvironment(
        dirs=build_dirs(tmp_path / "Doom"),
        steam=scenario_steam(tmp_path),
        device=DECK,
        graphics=GraphicsState(GraphicsSettings("deck"), "deck", "Steam Deck", ()),
        apply_graphics=False,
        steamos_ok=True,
        steamos_msg="SteamOS detected",
    )
    return dataclasses.replace(environment, **changes)


def install(
    request: InstallRequest,
    environment: InstallEnvironment,
    *,
    downloader: FakeDownloader | None = None,
    releases: FakeReleaseSource = RELEASES,
    running: tuple[str, ...] = (),
) -> list:
    dry_run = request.dry_run
    workspace_factory = dry_run_workspace if dry_run else file_workspace
    return run_install(
        request,
        environment,
        LOGGER,
        sources=UpstreamSources(downloader or FakeDownloader(DOWNLOADS, dry_run=dry_run), releases, FakeModDBSource()),
        steamos_detector=lambda: (True, "SteamOS test"),
        workspace=workspace_factory(environment.dirs.backups, WORKSPACE_LOGGER),
        clock=FakeClock(),
        steam_library=FakeSteamLibrary(),
        process_detector=lambda programs: any(program in running for program in programs),
    )


def use_case_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == LOGGER_NAME]


def docs_text(dirs: Dirs) -> str:
    docs = [*sorted(dirs.docs.glob("*.md")), dirs.brutal / "README.md", dirs.project_brutality / "README.md"]
    return "".join(path.read_text(encoding="utf-8") for path in docs)


def test_install_downloads_tools_and_mods_and_records_them(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    environment = install_environment(tmp_path)
    dirs = environment.dirs

    with caplog.at_level(logging.INFO):
        install(install_request(), environment)

    assert (dirs.doomrunner / "DoomRunner.exe").read_bytes() == b"doomrunner"
    assert (dirs.uzdoom / "uzdoom.exe").read_bytes() == b"uzdoom"
    assert (dirs.configs / "device.json").read_text(encoding="utf-8") == (
        json.dumps({"mode": "deck", "evidence": "test evidence"}, indent=2) + "\n"
    )
    brutal = dirs.brutal / "brutal-doom.pk3"
    project_brutality = dirs.project_brutality / "project-brutality.pk3"
    messages = use_case_messages(caplog)
    assert f"Brutal Doom alias: {brutal}" in messages
    assert f"Project Brutality alias: {project_brutality}" in messages
    assert "Restart Steam before expecting the non-Steam shortcut to appear in Gaming Mode" in messages
    assert not any(message.startswith("Environment warning") for message in messages)
    manifest = json.loads((dirs.doomrunner_config / "preset-manifest.json").read_text(encoding="utf-8"))
    assert {preset["name"] for preset in manifest["presets"]} >= {"Brutal Doom", "Project Brutality"}
    docs = docs_text(dirs)
    for expected in (
        "Steam app 2280",
        f"`{brutal}`",
        f"`{project_brutality}`",
        f"`{BRUTAL_DOOM_MODDB_URL}`",
        f"`https://github.com/{PROJECT_BRUTALITY_REPO}`",
        "On Steam Deck, DoomDeck generates and deploys the Steam Deck profile",
        "the saved deck preset",
    ):
        assert expected in docs


def test_install_adds_the_shortcut_with_its_proton_mapping_and_deck_screen_size(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)
    steam = environment.steam
    assert steam.shortcuts_vdf is not None

    existing_options = doomrunner_options_paths(environment.dirs)[1]
    existing_options.parent.mkdir(parents=True)
    existing_options.write_text("{}", encoding="utf-8")

    install(install_request(), environment)

    shortcuts = json.loads(steam.shortcuts_vdf.read_text(encoding="utf-8"))["shortcuts"]
    assert [entry["appname"] for entry in shortcuts.values()] == ["Doom Runner"]
    localconfig = json.loads((steam.shortcuts_vdf.parent / "localconfig.vdf").read_text(encoding="utf-8"))
    assert [tool["name"] for tool in localconfig["compat_tools"].values()] == ["proton_10"]
    video = json.loads(existing_options.read_text(encoding="utf-8"))["video_options"]
    assert (video["resolution_x"], video["resolution_y"]) == (1280, 800)


def test_desktop_install_writes_desktop_docs_and_screen_size(tmp_path: Path) -> None:
    environment = install_environment(
        tmp_path, device=DESKTOP, graphics=GraphicsState(GraphicsSettings("balanced"), "balanced", "GPU", ())
    )

    existing_options = doomrunner_options_paths(environment.dirs)[1]
    existing_options.parent.mkdir(parents=True)
    existing_options.write_text("{}", encoding="utf-8")

    install(install_request(), environment)

    video = json.loads(existing_options.read_text(encoding="utf-8"))["video_options"]
    assert (video["resolution_x"], video["resolution_y"]) == (0, 0)
    assert "This installation does not deploy a Steam Deck profile." in docs_text(environment.dirs)


@pytest.mark.parametrize(
    ("steamos_ok", "message", "warned"),
    [(False, "Unknown OS", True), (False, "Linux detected, not SteamOS", False), (True, "SteamOS detected", False)],
)
def test_install_warns_only_about_unsupported_environments(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, steamos_ok: bool, message: str, warned: bool
) -> None:
    with caplog.at_level(logging.INFO):
        install(install_request(), install_environment(tmp_path, steamos_ok=steamos_ok, steamos_msg=message))

    assert (f"Environment warning: {message}" in use_case_messages(caplog)) is warned


def test_install_reports_mods_it_did_not_install(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    request = install_request(brutal_doom=ModRequest(skip=True), project_brutality=ModRequest(skip=True))

    with caplog.at_level(logging.INFO):
        install(request, install_environment(tmp_path))

    messages = use_case_messages(caplog)
    assert (
        "Brutal Doom is not installed. Rerun without --skip-downloads/--skip-brutal-doom or use --brutal-doom-file."
    ) in messages
    assert (
        "Project Brutality is not installed. Rerun without --skip-downloads/--skip-project-brutality "
        "or use --project-brutality-file."
    ) in messages


def test_install_uses_an_explicit_tool_download_instead_of_the_release(tmp_path: Path) -> None:
    explicit = "https://example.com/custom/DoomRunner.zip"
    downloader = FakeDownloader({**DOWNLOADS, explicit: app_zip("DoomRunner.exe", b"custom")})
    releases = FakeReleaseSource(windows={"UZDoom/UZDoom": release("uzdoom.zip", UZDOOM_URL)})
    environment = install_environment(tmp_path)

    install(install_request(doomrunner_asset_url=explicit), environment, downloader=downloader, releases=releases)

    assert (environment.dirs.doomrunner / "DoomRunner.exe").read_bytes() == b"custom"


def test_forced_install_downloads_tools_again(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)
    environment.dirs.downloads.mkdir(parents=True)
    (environment.dirs.downloads / "DoomRunner.zip").write_bytes(b"stale")

    install(install_request(force_download=True), environment)

    assert (environment.dirs.doomrunner / "DoomRunner.exe").read_bytes() == b"doomrunner"


def test_install_without_a_shortcuts_file_stops_before_the_shortcut(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)
    environment = dataclasses.replace(environment, steam=dataclasses.replace(environment.steam, shortcuts_vdf=None))

    with pytest.raises(DoomDeckError) as raised:
        install(install_request(), environment)

    assert str(raised.value) == (
        "Could not locate Steam userdata/config/shortcuts.vdf path. Use --steam-root and/or --steam-user-id."
    )


def test_install_with_steam_running_needs_permission(tmp_path: Path) -> None:
    with pytest.raises(DoomDeckError, match="Steam appears to be running"):
        install(install_request(), install_environment(tmp_path), running=("steam",))


def test_install_with_doom_runner_open_stops_before_changing_anything(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)
    downloader = FakeDownloader(DOWNLOADS)

    with pytest.raises(DoomDeckError) as raised:
        install(install_request(), environment, downloader=downloader, running=("DoomRunner.exe",))

    assert str(raised.value) == "Doom Runner appears to be running. Close it before installing."

    assert downloader.calls == []
    assert not environment.dirs.root.exists()


def test_install_may_run_with_doom_runner_open_when_it_changes_neither_doom_runner_nor_its_options(
    tmp_path: Path,
) -> None:
    environment = install_environment(tmp_path)
    for directory, exe in ((environment.dirs.doomrunner, "DoomRunner.exe"), (environment.dirs.uzdoom, "uzdoom.exe")):
        directory.mkdir(parents=True)
        (directory / exe).write_bytes(b"installed")

    install(
        install_request(
            skip_downloads=True,
            skip_doomrunner_live_config=True,
            brutal_doom=ModRequest(skip=True),
            project_brutality=ModRequest(skip=True),
        ),
        environment,
        running=("DoomRunner.exe",),
    )

    assert (environment.dirs.configs / "device.json").exists()


def test_dry_run_that_skips_doom_runner_options_may_run_with_doom_runner_open(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)

    items = install(
        install_request(
            dry_run=True,
            skip_doomrunner_live_config=True,
            brutal_doom=ModRequest(url=BRUTAL_URL, dry_run=True),
            project_brutality=ModRequest(url=PROJECT_BRUTALITY_URL, dry_run=True),
        ),
        environment,
        running=("DoomRunner.exe",),
    )

    assert "Device profile: deck (test evidence)" in [item.message for item in items]
    assert not environment.dirs.root.exists()


@pytest.mark.parametrize(
    "changes",
    [
        {"skip_downloads": True},
        {"skip_doomrunner_live_config": True},
        {"skip_downloads": True, "skip_doomrunner_live_config": True, "doomrunner_asset_url": DOOMRUNNER_URL},
    ],
    ids=["writes options", "may update Doom Runner", "explicit Doom Runner download"],
)
def test_install_that_changes_doom_runner_or_its_options_needs_it_closed(tmp_path: Path, changes: dict) -> None:
    environment = install_environment(tmp_path)
    for directory, exe in ((environment.dirs.doomrunner, "DoomRunner.exe"), (environment.dirs.uzdoom, "uzdoom.exe")):
        directory.mkdir(parents=True)
        (directory / exe).write_bytes(b"installed")

    with pytest.raises(DoomDeckError, match="Doom Runner appears to be running"):
        install(install_request(**changes), environment, running=("DoomRunner.exe",))

    assert (environment.dirs.doomrunner / "DoomRunner.exe").read_bytes() == b"installed"
    assert not (environment.dirs.configs / "device.json").exists()


def test_install_may_modify_steam_files_while_steam_runs_when_allowed(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)
    assert environment.steam.shortcuts_vdf is not None

    install(install_request(allow_steam_running=True), environment, running=("steam",))

    assert environment.steam.shortcuts_vdf.exists()


def test_dry_run_install_only_reports_the_steam_shutdown_and_validates_without_running_launchers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    empty_path = tmp_path / "no-commands"
    empty_path.mkdir()
    monkeypatch.setenv("PATH", str(empty_path))
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    environment = install_environment(tmp_path)
    request = install_request(
        dry_run=True,
        shutdown_steam=True,
        brutal_doom=ModRequest(url=BRUTAL_URL, dry_run=True),
        project_brutality=ModRequest(url=PROJECT_BRUTALITY_URL, dry_run=True),
    )

    with caplog.at_level(logging.INFO):
        items = install(request, environment, running=("steam",))

    messages = use_case_messages(caplog)
    assert "Request Steam shutdown" in messages
    assert not any(message.startswith("Steam command not found") for message in messages)
    assert not (environment.dirs.configs / "device.json").exists()
    assert "Device profile: deck (test evidence)" in [item.message for item in items]


def test_skipping_live_config_leaves_doom_runner_options_alone(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)

    install(install_request(skip_doomrunner_live_config=True), environment)

    assert not any(path.exists() for path in doomrunner_options_paths(environment.dirs))


def test_options_policy_note_records_the_managed_files(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)
    dirs = environment.dirs

    install(install_request(experimental_doomrunner_config=True), environment)

    note = {
        "note": "Generated Doom Runner options.json copies are enabled by default.",
        "managed_options_json": str(doomrunner_options_paths(dirs)[0]),
        "managed_compatibility_options_json": str(doomrunner_options_paths(dirs)[1]),
        "backup_directory": str(dirs.backups),
        "generated_from": [
            str(dirs.doomrunner_config / "preset-manifest.json"),
            str(dirs.docs / "DOOM_RUNNER_SETUP.md"),
        ],
        "experimental_requested": True,
        "result": "This flag is kept for compatibility; generated options.json copies are now written by default.",
    }
    path = dirs.doomrunner_config / "options-json-policy.json"
    assert path.read_text(encoding="utf-8") == json.dumps(note, indent=2) + "\n"


def test_reinstall_applies_only_the_graphics_fields_the_user_changed(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)
    install(install_request(), environment)
    dirs = environment.dirs
    ini = dirs.uzdoom_config / "classic" / "uzdoom.ini"
    ini.write_text("[GlobalSettings]\nvid_defwidth=640\nvid_maxfps=60\n", encoding="utf-8")
    options_path = doomrunner_options_paths(dirs)[1]
    options = json.loads(options_path.read_text(encoding="utf-8"))
    options["video_options"]["resolution_x"] = 640
    options_path.write_text(json.dumps(options), encoding="utf-8")
    custom = GraphicsState(GraphicsSettings("custom", 1600, 900, fps=30), "deck", "Steam Deck", ())

    install(
        install_request(graphics=GraphicsRequest(fps="30")),
        dataclasses.replace(environment, graphics=custom, apply_graphics=True),
    )

    assert ini.read_text(encoding="utf-8") == "[GlobalSettings]\nvid_defwidth=640\nvid_maxfps=30\n"
    assert json.loads(options_path.read_text(encoding="utf-8"))["video_options"]["resolution_x"] == 640


def test_install_validates_with_the_environment_check_it_was_given(tmp_path: Path) -> None:
    items = install(install_request(), install_environment(tmp_path))

    assert "SteamOS test" in [item.message for item in items]


def test_dry_run_install_treats_existing_launchers_as_valid(tmp_path: Path) -> None:
    environment = install_environment(tmp_path)
    script = environment.dirs.launchers / "Mine.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/usr/bin/env bash\nif then\n", encoding="utf-8")
    request = install_request(
        dry_run=True,
        brutal_doom=ModRequest(url=BRUTAL_URL, dry_run=True),
        project_brutality=ModRequest(url=PROJECT_BRUTALITY_URL, dry_run=True),
    )

    items = install(request, environment)

    syntax = next(item for item in items if item.message == f"Shell syntax valid for {script}")
    assert syntax.level.name == "PASS"


def test_install_docs_name_the_installed_mod_and_stale_launchers_are_removed(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    environment = install_environment(tmp_path)
    dirs = environment.dirs
    stale = dirs.launchers / "Old_Preset.sh"
    stale.parent.mkdir(parents=True)
    stale.write_text("DOOMDECK_WINDOWS_PROTON_PRESET='Old'\n", encoding="utf-8")

    with caplog.at_level(logging.INFO):
        install(install_request(), environment)

    assert "not found yet" not in docs_text(dirs)
    assert not stale.exists()
    assert f"Remove stale generated launcher: {stale}" in use_case_messages(caplog)

