"""The install plan DoomDeck prints before an install, for each device and Steam setup."""
from __future__ import annotations

from pathlib import Path

from doomdeck.application.graphics import GraphicsRequest
from doomdeck.application.install import (
    InstallEnvironment,
    InstallRequest,
    build_install_plan,
    planned_install_actions,
)
from doomdeck.application.mod_resolution import ModRequest
from doomdeck.domain.device import DeviceMode, DeviceProfile
from doomdeck.domain.graphics import GraphicsSettings, GraphicsState
from doomdeck.domain.models import Dirs, SteamInfo
from doomdeck.domain.paths import build_dirs

STEPS_AFTER_DETECTION = [
    "Install or reuse Windows Doom Runner for Proton",
    "Install or reuse Windows UZDoom for Proton",
    "Copy user-owned game IWADs from Steam and supplied game directories into the managed tree",
    "Create UZDoom classic/modern/modded config templates and Steam launch metadata",
]
STEPS_AFTER_INPUT = [
    "Check/update Brutal Doom from ModDB or install a supplied .pk3/.zip",
    "Check/update Project Brutality from GitHub and add a Doom Runner preset",
    "Generate Doom Runner options.json copies, setup guide, and stable preset manifest",
]


def found_steam(tmp_path: Path) -> SteamInfo:
    root = tmp_path / "Steam"
    return SteamInfo(root, "123", root / "shortcuts.vdf", (root,), root / "steamapps" / "common" / "DOOM")


def test_deck_plan_with_steam_found_lists_every_step_in_order(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    steam = found_steam(tmp_path)

    plan = build_install_plan(
        dirs=dirs, steam=steam, appid="2280", steamos_msg="SteamOS detected", skip_steam_shortcut=False,
        device_msg="Device profile: deck (test)",
    )

    assert [action.id for action in plan.actions][:3] == ["managed-layout", "steamos-check", "device-detection"]
    assert plan.actions[-1].id == "steam-shortcut"
    assert plan.render_actions() == [
        f"Create/update managed layout under {dirs.root}",
        "Linux environment check: SteamOS detected",
        "Device profile: deck (test)",
        f"Detect Steam root: {steam.steam_root}",
        f"Detect Steam DOOM + DOOM II app 2280: {steam.app_install_dir}",
        *STEPS_AFTER_DETECTION,
        "Generate a Steam Deck Steam Input profile",
        *STEPS_AFTER_INPUT,
        f"Add/update the single Steam non-Steam shortcut for Windows Doom Runner at {steam.shortcuts_vdf}",
    ]


def test_desktop_plan_without_steam_reports_what_was_not_found(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    plan = build_install_plan(
        dirs=dirs, steam=SteamInfo(None, None, None, (), None), appid="2280", steamos_msg="Linux",
        skip_steam_shortcut=False, deck=False,
    )

    assert plan.render_actions() == [
        f"Create/update managed layout under {dirs.root}",
        "Linux environment check: Linux",
        "Detect Steam root: not found",
        "Detect Steam DOOM + DOOM II app 2280: not found",
        *STEPS_AFTER_DETECTION,
        "Leave Steam Input controller layout unchanged",
        *STEPS_AFTER_INPUT,
        "Add/update the single Steam non-Steam shortcut for Windows Doom Runner at unknown shortcuts.vdf",
    ]


def request(*, skip_steam_shortcut: bool) -> InstallRequest:
    return InstallRequest(
        dry_run=True,
        skip_downloads=True,
        force_download=False,
        doomrunner_asset_url=None,
        uzdoom_asset_url=None,
        game_dirs=(),
        graphics=GraphicsRequest(),
        brutal_doom=ModRequest(),
        project_brutality=ModRequest(),
        skip_steam_shortcut=skip_steam_shortcut,
        skip_doomrunner_live_config=False,
        allow_steam_running=False,
        shutdown_steam=False,
        proton_compat_tool="proton_10",
        experimental_doomrunner_config=False,
    )


def environment(dirs: Dirs, steam: SteamInfo, mode: DeviceMode, *, apply_graphics: bool) -> InstallEnvironment:
    return InstallEnvironment(
        dirs=dirs,
        steam=steam,
        device=DeviceProfile(mode, "test evidence"),
        graphics=GraphicsState(GraphicsSettings("balanced"), "balanced", "desktop GPU", ("GPU: test",)),
        apply_graphics=apply_graphics,
        steamos_ok=False,
        steamos_msg="Linux detected, not SteamOS",
    )


def test_planned_install_lists_device_steam_and_graphics_steps(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    steam = found_steam(tmp_path)

    actions = planned_install_actions(request(skip_steam_shortcut=False), environment(dirs, steam, "desktop", apply_graphics=True))

    assert actions == [
        f"Create/update managed layout under {dirs.root}",
        "Linux environment check: Linux detected, not SteamOS",
        "Device profile: desktop (test evidence)",
        f"Detect Steam root: {steam.steam_root}",
        f"Detect Steam DOOM + DOOM II app 2280: {steam.app_install_dir}",
        *STEPS_AFTER_DETECTION,
        "Leave Steam Input controller layout unchanged",
        *STEPS_AFTER_INPUT,
        f"Add/update the single Steam non-Steam shortcut for Windows Doom Runner at {steam.shortcuts_vdf}",
        "GPU: test",
        "Recommended graphics: balanced (desktop GPU)",
        "Selected graphics: balanced; resolution native / game default; FPS preset default; Doom Runner monitor index 0",
        "Apply graphics settings",
    ]


def test_planned_install_without_the_shortcut_step_keeps_graphics_as_they_are(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    actions = planned_install_actions(
        request(skip_steam_shortcut=True), environment(dirs, found_steam(tmp_path), "deck", apply_graphics=False)
    )

    assert "Generate a Steam Deck Steam Input profile" in actions
    assert not any("non-Steam shortcut" in action for action in actions)
    assert actions[-1] == "Preserve existing graphics settings"
