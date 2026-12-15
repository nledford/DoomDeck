"""Validation of the Steam Input profile, Steam shortcuts and Proton mapping."""
from __future__ import annotations

from doomdeck.application.control_mapping import build_default_control_scheme
from doomdeck.application.doomrunner_validation import validate_doomrunner_options_path
from doomdeck.application.ports import SteamLibrary
from doomdeck.application.steam import doomrunner_proton_options_path
from doomdeck.application.steam_input import managed_steam_input_profile_path
from doomdeck.application.validation_items import add_validation_item
from doomdeck.domain.control_mapping import ControlAction
from doomdeck.domain.models import Dirs, DoomDeckError, SteamInfo, ValidationItem


def _vdf_named_blocks(text: str, name: str) -> list[str]:
    marker = f'"{name}"'
    blocks: list[str] = []
    search_start = 0
    while (marker_start := text.find(marker, search_start)) >= 0:
        block_start = text.find("{", marker_start + len(marker))
        if block_start < 0:
            break
        depth = 0
        for index in range(block_start, len(text)):
            if text[index] == "{":
                depth += 1
            elif text[index] == "}":
                depth -= 1
                if depth == 0:
                    blocks.append(text[marker_start : index + 1])
                    search_start = index + 1
                    break
        else:
            break
    return blocks


def _vdf_group_block(text: str, group_id: str) -> str | None:
    id_entry = f'"id"\t\t"{group_id}"'
    matches = [block for block in _vdf_named_blocks(text, "group") if id_entry in block]
    return matches[0] if len(matches) == 1 else None


def validate_steam_input_profile(items: list[ValidationItem], dirs: Dirs, steam_library: SteamLibrary) -> None:
    path = managed_steam_input_profile_path(dirs)
    if not path.exists():
        add_validation_item(items, "FAIL", f"DoomDeck Steam Input profile missing: {path}")
        return
    text = path.read_text(encoding="utf-8", errors="ignore")
    lower = text.lower()
    layout = build_default_control_scheme()
    serialized_bindings = [
        binding.output.steam_input_binding()
        for binding in layout.bindings
        if binding.input_slot
    ]
    serialized_slots = [f'"{binding.input_slot}"' for binding in layout.bindings if binding.input_slot]
    core_bindings_ok = all(
        needle in text
        for needle in [
            '"controller_type"\t\t"controller_neptune"',
            layout.name,
            *serialized_bindings,
            *serialized_slots,
        ]
    )
    gyro_disabled = not layout.gyro_enabled and "gyro active" not in lower and '"gyro"' not in lower
    quickload_binding = next(
        (binding for binding in layout.bindings if binding.action == ControlAction.QUICK_LOAD),
        None,
    )
    expected_profile = steam_library.render_input_layout(layout)
    expected_switches_group = _vdf_group_block(expected_profile, "6")
    installed_switches_group = _vdf_group_block(text, "6")
    quickload_safe = (
        quickload_binding is not None
        and quickload_binding.activation == "Long_Press"
        and quickload_binding.long_press_ms is not None
        and text.count(f'"{quickload_binding.input_slot}"')
        == expected_profile.count(f'"{quickload_binding.input_slot}"')
        and expected_switches_group is not None
        and installed_switches_group == expected_switches_group
    )
    add_validation_item(items, "PASS" if core_bindings_ok else "FAIL", f"DoomDeck Steam Input keyboard/mouse bindings: {path}")
    add_validation_item(items, "PASS" if gyro_disabled else "FAIL", f"DoomDeck Steam Input gyro is disabled: {path}")
    add_validation_item(items, "PASS" if quickload_safe else "FAIL", f"DoomDeck Steam Input quick load requires long press: {path}")


def validate_steam(items: list[ValidationItem], dirs: Dirs, steam: SteamInfo, *, steam_library: SteamLibrary, steam_appid: str, deck: bool) -> None:
    doomrunner_exe = dirs.doomrunner / "DoomRunner.exe"
    if steam.steam_root:
        add_validation_item(items, "PASS", f"Steam root detected: {steam.steam_root}")
    else:
        add_validation_item(items, "WARN", "Steam root not detected")
    if steam.app_install_dir:
        add_validation_item(items, "PASS", f"Steam app {steam_appid} install detected: {steam.app_install_dir}")
    else:
        add_validation_item(items, "PASS", f"Optional Steam DOOM + DOOM II app {steam_appid} not detected")

    if steam.shortcuts_vdf and steam.shortcuts_vdf.exists():
        try:
            doomrunner_shortcuts: list[tuple[int | None, str]] = []
            extra_preset_shortcuts: list[str] = []
            for shortcut in steam_library.read_shortcuts(steam.shortcuts_vdf):
                if shortcut.appname == "Doom Runner":
                    doomrunner_shortcuts.append((shortcut.appid, shortcut.exe))
                elif shortcut.appname.startswith("DoomDeck - "):
                    extra_preset_shortcuts.append(shortcut.appname)
            expected_doomrunner_shortcuts = [
                (appid, exe) for appid, exe in doomrunner_shortcuts if str(doomrunner_exe) in exe
            ]
            if len(doomrunner_shortcuts) == 1 and expected_doomrunner_shortcuts:
                add_validation_item(items, "PASS", "Exactly one Steam shortcut exists for Windows Doom Runner with expected executable path")
            elif not doomrunner_shortcuts:
                add_validation_item(items, "WARN", f"No Doom Runner shortcut found in {steam.shortcuts_vdf}")
            elif len(doomrunner_shortcuts) == 1:
                add_validation_item(items, "WARN", f"Steam shortcut named Doom Runner exists but exe differs: {doomrunner_shortcuts[0][1]}")
            else:
                add_validation_item(items, "FAIL", f"Multiple Doom Runner Steam shortcuts exist: {len(doomrunner_shortcuts)}")
            if extra_preset_shortcuts:
                add_validation_item(
                    items,
                    "FAIL",
                    f"No extra DoomDeck preset Steam shortcuts remain: {', '.join(sorted(extra_preset_shortcuts))}",
                )
            else:
                add_validation_item(items, "PASS", "No extra DoomDeck preset Steam shortcuts remain")
            doomdeck_appids = [appid for appid, _exe in expected_doomrunner_shortcuts if appid is not None]
            add_validation_item(
                items,
                "PASS" if doomdeck_appids else "WARN",
                "Steam shortcut appid is available for Doom Runner Proton mapping",
            )
            _validate_steam_compat_mapping(items, steam, doomdeck_appids, steam_library)
            _validate_doomrunner_proton_options(items, dirs, steam, doomdeck_appids, deck=deck)
        except DoomDeckError as exc:
            add_validation_item(items, "FAIL", f"Could not parse shortcuts.vdf: {exc}")
    else:
        add_validation_item(items, "WARN", "Steam shortcuts.vdf does not exist yet or Steam user was not detected")


def _validate_doomrunner_proton_options(items: list[ValidationItem], dirs: Dirs, steam: SteamInfo, appids: list[int], *, deck: bool) -> None:
    for appid in appids:
        proton_options = doomrunner_proton_options_path(steam, appid)
        if proton_options is not None and proton_options.exists():
            validate_doomrunner_options_path(
                items,
                dirs,
                proton_options,
                "Doom Runner Proton-prefix",
                missing_level="WARN",
                deck=deck,
            )
        elif proton_options is not None:
            add_validation_item(items, "WARN", f"Doom Runner Proton-prefix options missing: {proton_options}")


def _validate_steam_compat_mapping(items: list[ValidationItem], steam: SteamInfo, appids: list[int], steam_library: SteamLibrary) -> None:
    if not appids:
        return
    localconfig = steam.localconfig_vdf or (steam.shortcuts_vdf.parent / "localconfig.vdf" if steam.shortcuts_vdf else None)
    if not localconfig or not localconfig.exists():
        add_validation_item(items, "WARN", "Steam localconfig.vdf does not exist yet; Proton compatibility mapping cannot be confirmed")
        return
    mapped = steam_library.compat_tool_appids(localconfig, appids)
    if mapped is None:
        add_validation_item(items, "WARN", f"Steam Proton compatibility mapping is missing or malformed: {localconfig}")
        return
    add_validation_item(
        items,
        "PASS" if mapped else "WARN",
        f"Steam Proton compatibility mapping exists for DoomDeck shortcuts: {localconfig}",
    )
