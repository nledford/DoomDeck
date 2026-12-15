from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

from bdd_support import FEATURES_DIR, LOGGER
from bdd_support import managed_dirs as _dirs
from bdd_support import steam_shortcuts_path as _shortcuts_path
from pytest_bdd import given, scenarios, then, when

from doomdeck import cli
from doomdeck.application.doomrunner import (
    doomrunner_options_paths,
)
from doomdeck.application.steam_input import steam_input_profile_path
from doomdeck.domain.proton import proton_linux_path
from doomdeck.infrastructure.binary_vdf import BKV_OBJECT, BinaryVDF
from doomdeck.infrastructure.steam_shortcuts import (
    empty_shortcuts_root,
    get_bkv_str,
    load_shortcuts,
    make_shortcut_entry,
    shortcut_entries,
)

scenarios(str(FEATURES_DIR / "install_doomrunner_steam_flow.feature"))


def _prepare_fake_steam_install(context: dict[str, Any]) -> None:
    steam_root = context["steam_root"]
    app_dir = steam_root / "steamapps" / "common" / "DOOM + DOOM II"
    (app_dir / "rerelease" / "base").mkdir(parents=True, exist_ok=True)
    (app_dir / "rerelease" / "base" / "doom2.wad").write_bytes(b"iwad")
    (steam_root / "steamapps").mkdir(parents=True, exist_ok=True)
    (steam_root / "steamapps" / "appmanifest_2280.acf").write_text(
        '"AppState"\n{\n    "appid" "2280"\n    "installdir" "DOOM + DOOM II"\n}\n',
        encoding="utf-8",
    )
    (_shortcuts_path(context).parent).mkdir(parents=True, exist_ok=True)


def _prepare_installable_artifacts(context: dict[str, Any]) -> None:
    dirs = _dirs(context)
    (dirs.doomrunner).mkdir(parents=True, exist_ok=True)
    (dirs.uzdoom).mkdir(parents=True, exist_ok=True)
    (dirs.brutal).mkdir(parents=True, exist_ok=True)
    (dirs.doomrunner / "DoomRunner.exe").write_bytes(b"doomrunner")
    (dirs.uzdoom / "uzdoom.exe").write_bytes(b"uzdoom")
    (dirs.brutal / "brutal-doom.pk3").write_bytes(b"brutal")


def _run_install(context: dict[str, Any]) -> None:
    context["monkeypatch"].setattr(cli, "detect_steamos", lambda: (True, "SteamOS test fixture"))
    result = cli.main(
        [
            "install",
            "--device",
            context.get("device", "deck"),
            "--root",
            str(context["root"]),
            "--steam-root",
            str(context["steam_root"]),
            "--steam-user-id",
            "123",
            "--skip-downloads",
            "--skip-project-brutality",
            "--allow-steam-running",
            *context.get("graphics_args", []),
            *(arg for path in context.get("game_dirs", []) for arg in ("--game-dir", str(path))),
        ]
    )
    context["install_result"] = result
    assert result == 0


def _shortcut_names(context: dict[str, Any]) -> list[str]:
    shortcuts = shortcut_entries(load_shortcuts(_shortcuts_path(context)))
    return [
        get_bkv_str(value.value, "appname", "AppName")
        for value in shortcuts.values()
        if value.type_code == BKV_OBJECT
    ]


def _doomrunner_options(context: dict[str, Any]) -> dict[str, Any]:
    path = doomrunner_options_paths(_dirs(context))[0]
    return json.loads(path.read_text(encoding="utf-8"))


@given("a Steam user has DOOM + DOOM II installed")
def steam_user_has_doom_installed(bdd_context: dict[str, Any]) -> None:
    _prepare_fake_steam_install(bdd_context)


@given("a Steam user has Strife game files outside Steam")
def steam_user_has_strife_outside_steam(bdd_context: dict[str, Any]) -> None:
    source = bdd_context["root"].parent / "owned-strife"
    source.mkdir()
    (source / "strife1.wad").write_bytes(b"strife iwad")
    (source / "voices.wad").write_bytes(b"dialogue")
    bdd_context["game_dirs"] = [source]
    (_shortcuts_path(bdd_context).parent).mkdir(parents=True, exist_ok=True)


@given("a Steam user has Freedoom and expansion game files outside Steam")
def steam_user_has_freedoom_and_expansions(bdd_context: dict[str, Any]) -> None:
    root = bdd_context["root"].parent
    sources = {
        "freedoom": ["freedoom1.wad", "freedoom2.wad", "freedm.wad"],
        "hexen-base": ["hexen.wad"],
        "hexen-expansion": ["hexdd.wad"],
        "strife-base": ["strife1.wad"],
        "strife-expansion": ["sve.wad", "voices.wad"],
    }
    bdd_context["game_dirs"] = []
    for name, files in sources.items():
        source = root / name
        source.mkdir()
        for filename in files:
            (source / filename).write_bytes(filename.encode("ascii"))
        bdd_context["game_dirs"].append(source)
    (_shortcuts_path(bdd_context).parent).mkdir(parents=True, exist_ok=True)


@given("the user selects an ultrawide monitor configuration")
def user_selects_ultrawide(bdd_context: dict[str, Any]) -> None:
    bdd_context["device"] = "desktop"
    bdd_context["graphics_args"] = [
        "--graphics-preset", "high", "--resolution", "3440x1440", "--fps", "100", "--monitor-index", "1",
    ]


@given("the user selects desktop defaults")
def user_selects_desktop_defaults(bdd_context: dict[str, Any]) -> None:
    bdd_context["device"] = "desktop"


@given("DoomDeck can install DoomRunner, UZDoom, an IWAD, and Brutal Doom")
def doomdeck_can_install_tools_and_brutal_doom(bdd_context: dict[str, Any]) -> None:
    _prepare_installable_artifacts(bdd_context)


@given("DoomDeck has already created a Doom Runner shortcut")
def doomdeck_has_existing_doomrunner_shortcut(bdd_context: dict[str, Any]) -> None:
    _prepare_fake_steam_install(bdd_context)
    _prepare_installable_artifacts(bdd_context)
    shortcuts_path = _shortcuts_path(bdd_context)
    root = empty_shortcuts_root()
    shortcuts = shortcut_entries(root)
    shortcuts["0"] = make_shortcut_entry(
        "Doom Runner",
        Path("/old/DoomRunner.exe"),
        Path("/old"),
        tags=["Doom"],
    )
    shortcuts_path.write_bytes(BinaryVDF.dumps(root))


@given("an older DoomDeck preset shortcut also exists")
def older_preset_shortcut_exists(bdd_context: dict[str, Any]) -> None:
    shortcuts_path = _shortcuts_path(bdd_context)
    root = load_shortcuts(shortcuts_path)
    shortcuts = shortcut_entries(root)
    shortcuts["1"] = make_shortcut_entry(
        "DoomDeck - Brutal Doom",
        _dirs(bdd_context).uzdoom / "uzdoom.exe",
        _dirs(bdd_context).uzdoom,
        tags=["Doom"],
        launch_options="-iwad DOOM2.WAD",
    )
    shortcuts_path.write_bytes(BinaryVDF.dumps(root))


@when("the user runs DoomDeck install")
def user_runs_doomdeck_install(bdd_context: dict[str, Any]) -> None:
    _run_install(bdd_context)


@when("the user runs DoomDeck install again")
def user_runs_doomdeck_install_again(bdd_context: dict[str, Any]) -> None:
    _run_install(bdd_context)


@when("the user changes their UZDoom and Doom Runner graphics settings")
def user_changes_graphics(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    ini = dirs.uzdoom_config / "modern" / "uzdoom.ini"
    ini.write_text(ini.read_text() + "vid_defwidth=3440\nvid_defheight=1440\nvid_maxfps=100\n")
    options_path = doomrunner_options_paths(dirs)[0]
    options = json.loads(options_path.read_text())
    options["video_options"].update({"resolution_x": 3440, "resolution_y": 1440, "monitor_idx": 2})
    options_path.write_text(json.dumps(options))


@then("DoomDeck applies the selected ultrawide graphics settings")
def ultrawide_graphics_applied(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    ini = (dirs.uzdoom_config / "modern" / "uzdoom.ini").read_text()
    autoexec = (dirs.uzdoom_config / "modern" / "autoexec.cfg").read_text()
    assert all(value in ini for value in ("vid_defwidth=3440", "vid_defheight=1440", "vid_maxfps=100"))
    assert all(value not in autoexec for value in ("vid_defwidth", "vid_defheight", "vid_maxfps"))
    video = _doomrunner_options(bdd_context)["video_options"]
    assert (video["resolution_x"], video["resolution_y"], video["monitor_idx"]) == (3440, 1440, 1)


@then("the user's graphics settings remain unchanged")
def graphics_remain_unchanged(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    ini = (dirs.uzdoom_config / "modern" / "uzdoom.ini").read_text()
    assert all(value in ini for value in ("vid_defwidth=3440", "vid_defheight=1440", "vid_maxfps=100"))
    video = _doomrunner_options(bdd_context)["video_options"]
    assert (video["resolution_x"], video["resolution_y"], video["monitor_idx"]) == (3440, 1440, 2)


@then("Steam has exactly one Doom Runner shortcut")
@then("Steam still has exactly one Doom Runner shortcut")
def steam_has_one_doomrunner_shortcut(bdd_context: dict[str, Any]) -> None:
    assert _shortcut_names(bdd_context).count("Doom Runner") == 1


@then("Steam has a DoomDeck Steam Input profile for the Doom Runner shortcut")
def steam_has_doomdeck_steam_input_profile(bdd_context: dict[str, Any]) -> None:
    steam = cli.discover_steam(
        cli.SteamDiscoverySettings(str(bdd_context["steam_root"]), "123"),
        LOGGER,
    )
    profile_path = steam_input_profile_path(steam)
    assert profile_path is not None
    text = profile_path.read_text(encoding="utf-8")
    assert "DoomDeck Hybrid KB/M" in text
    assert "gyro active" not in text.lower()


@then("Steam has no DoomDeck Steam Input profile for the Doom Runner shortcut")
def steam_has_no_doomdeck_steam_input_profile(bdd_context: dict[str, Any]) -> None:
    steam = cli.discover_steam(cli.SteamDiscoverySettings(str(bdd_context["steam_root"]), "123"), LOGGER)
    profile_path = steam_input_profile_path(steam)
    assert profile_path is not None and not profile_path.exists()
    assert not (_dirs(bdd_context).steam_input_config / "doomrunner" / "controller_neptune.vdf").exists()


@then("DoomDeck leaves the display resolution and frame rate unforced")
def desktop_display_defaults(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    ini = (dirs.uzdoom_config / "modern" / "uzdoom.ini").read_text()
    autoexec = (dirs.uzdoom_config / "modern" / "autoexec.cfg").read_text()
    assert all(setting not in text for text in (ini, autoexec) for setting in ("vid_defwidth", "vid_defheight", "vid_maxfps"))
    options = _doomrunner_options(bdd_context)["video_options"]
    assert (options["resolution_x"], options["resolution_y"]) == (0, 0)
    assert cli.main(["validate", "--root", str(dirs.root), "--steam-root", str(bdd_context["steam_root"]), "--steam-user-id", "123"]) == 0


@then("DoomRunner has a Strife preset with dialogue and game controls")
def doomrunner_has_strife_preset(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    options = _doomrunner_options(bdd_context)
    preset = next(p for p in options["presets"] if p["name"] == "Strife")
    assert proton_linux_path(preset["selected_IWAD"]) == dirs.iwads / "STRIFE1.WAD"
    assert (dirs.iwads / "VOICES.WAD").read_bytes() == b"dialogue"
    assert preset["mods"] == []
    autoexec = (dirs.uzdoom_config / "strife" / "autoexec.cfg").read_text()
    for command in ("invprev", "invuse", "invnext", "showpop 1", "showpop 2", "showpop 3"):
        assert command in autoexec


@then("DoomRunner has Freedoom and expansion presets")
def doomrunner_has_freedoom_and_expansions(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    options = _doomrunner_options(bdd_context)
    presets = {preset["name"]: preset for preset in options["presets"]}
    expected = {
        "Freedoom: Phase 1": "FREEDOOM1.WAD",
        "Freedoom: Phase 2": "FREEDOOM2.WAD",
        "FreeDM": "FREEDM.WAD",
        "Hexen: Deathkings of the Dark Citadel": "HEXDD.WAD",
        "Strife: Veteran Edition": "SVE.WAD",
    }
    for name, filename in expected.items():
        assert proton_linux_path(presets[name]["selected_IWAD"]) == dirs.iwads / filename
        assert presets[name]["mods"] == []
    assert (dirs.iwads / "HEXEN.WAD").exists()
    assert (dirs.iwads / "STRIFE1.WAD").exists()
    assert (dirs.iwads / "VOICES.WAD").read_bytes() == b"voices.wad"
    for profile in ("hexen", "strife"):
        ini = (dirs.uzdoom_config / profile / "uzdoom.ini").read_text()
        assert "[IWADSearch.Directories]" in ini


@then("DoomRunner has no Doom or Doom mod presets")
def doomrunner_has_no_doom_presets(bdd_context: dict[str, Any]) -> None:
    names = {preset["name"] for preset in _doomrunner_options(bdd_context)["presets"]}
    assert names.isdisjoint({"Vanilla Doom", "UZDoom", "Brutal Doom", "Project Brutality"})


@then("no DoomDeck preset shortcuts remain")
def no_doomdeck_preset_shortcuts_remain(bdd_context: dict[str, Any]) -> None:
    assert all(not name.startswith("DoomDeck - ") for name in _shortcut_names(bdd_context))


@then("DoomRunner has a UZDoom engine configured")
def doomrunner_has_uzdoom_engine(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    options = _doomrunner_options(bdd_context)
    engine = next(engine for engine in options["engines"]["engine_list"] if engine["id"] == "doomdeck-uzdoom")
    assert engine["name"] == "UZDoom"
    assert proton_linux_path(engine["path"]) == dirs.uzdoom / "uzdoom.exe"


@then("DoomRunner has a Brutal Doom preset with an existing IWAD and mod file")
def doomrunner_has_brutal_doom_preset(bdd_context: dict[str, Any]) -> None:
    dirs = _dirs(bdd_context)
    options = _doomrunner_options(bdd_context)
    preset = next(preset for preset in options["presets"] if preset["name"] == "Brutal Doom")
    assert proton_linux_path(preset["selected_IWAD"]) == dirs.iwads / "DOOM2.WAD"
    checked_mods = [proton_linux_path(mod["path"]) for mod in preset["mods"] if mod["checked"]]
    assert checked_mods == [dirs.brutal / "brutal-doom.pk3"]


@then("the preset launch paths resolve to existing files")
def preset_launch_paths_resolve(bdd_context: dict[str, Any]) -> None:
    options = _doomrunner_options(bdd_context)
    preset = next(preset for preset in options["presets"] if preset["name"] == "Brutal Doom")
    assert proton_linux_path(preset["selected_IWAD"]).exists()
    assert all(proton_linux_path(mod["path"]).exists() for mod in preset["mods"] if mod["checked"])
    tokens = shlex.split(preset["additional_args"])
    for option in ["-config", "+exec"]:
        assert option in tokens
        assert proton_linux_path(tokens[tokens.index(option) + 1]).exists()
