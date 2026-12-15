"""Steam library adapter that reads and renders shortcuts.vdf, localconfig.vdf, and Steam Input files."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import cast

from doomdeck.domain.control_mapping import ControlScheme
from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.steam import ShortcutUpdate, SteamShortcut, compat_mapping_key
from doomdeck.infrastructure.binary_vdf import BKV_OBJECT, BinaryVDF, BKVValue
from doomdeck.infrastructure.steam_compat import (
    TextVDFObject,
    dumps_text_vdf,
    load_text_vdf,
    set_compat_tool_mapping,
)
from doomdeck.infrastructure.steam_input_vdf import render_steam_input_layout
from doomdeck.infrastructure.steam_shortcuts import (
    get_bkv_str,
    load_shortcuts,
    shortcut_entries,
    upsert_shortcut,
)

COMPAT_TOOL_MAPPING_PATH = ("UserLocalConfigStore", "Software", "Valve", "Steam", "CompatToolMapping")


def _shortcut_appid(entry: OrderedDict[str, BKVValue], appname: str, shortcuts_path: Path) -> int | None:
    appid_value = entry.get("appid")
    if appid_value is None:
        return None
    try:
        return int(cast(int, appid_value.value))
    except (TypeError, ValueError) as exc:
        raise DoomDeckError(
            f"Steam shortcut {appname!r} in {shortcuts_path} has a malformed appid: {appid_value.value!r}"
        ) from exc


class VdfSteamLibrary:
    """Read Steam's VDF files from disk and render updated contents without writing them."""

    def read_shortcuts(self, shortcuts_path: Path) -> tuple[SteamShortcut, ...]:
        shortcuts: list[SteamShortcut] = []
        for value in shortcut_entries(load_shortcuts(shortcuts_path)).values():
            if value.type_code != BKV_OBJECT:
                continue
            entry = cast(OrderedDict[str, BKVValue], value.value)
            appname = get_bkv_str(entry, "appname", "AppName")
            shortcuts.append(
                SteamShortcut(
                    appname=appname,
                    exe=get_bkv_str(entry, "exe", "Exe"),
                    appid=_shortcut_appid(entry, appname, shortcuts_path),
                )
            )
        return tuple(shortcuts)

    def upsert_shortcut(
        self,
        shortcuts_path: Path,
        appname: str,
        exe: Path,
        start_dir: Path,
        *,
        tags: list[str],
        launch_options: str = "",
        match_exe: bool = True,
        remove_other: Callable[[str], bool] | None = None,
    ) -> ShortcutUpdate:
        root = load_shortcuts(shortcuts_path)
        result = upsert_shortcut(root, appname, exe, start_dir, tags=tags, launch_options=launch_options, match_exe=match_exe)
        removed: list[str] = []
        if remove_other is not None:
            shortcuts = shortcut_entries(root)
            for key, value in list(shortcuts.items()):
                if key == result.key or value.type_code != BKV_OBJECT:
                    continue
                other_name = get_bkv_str(cast(OrderedDict[str, BKVValue], value.value), "appname", "AppName")
                if remove_other(other_name):
                    del shortcuts[key]
                    removed.append(other_name or key)
        return ShortcutUpdate(
            appid=result.appid,
            key=result.key,
            created=result.created,
            removed=tuple(removed),
            content=BinaryVDF.dumps(root),
        )

    def set_compat_tool(self, localconfig_path: Path, appid: int, compat_tool: str) -> str:
        root = load_text_vdf(localconfig_path)
        set_compat_tool_mapping(root, appid, compat_tool)
        return dumps_text_vdf(root)

    def compat_tool_appids(self, localconfig_path: Path, appids: Iterable[int]) -> list[int] | None:
        """Return the appids with a compatibility tool mapping, or None when the mapping is malformed."""
        mapping: object = load_text_vdf(localconfig_path)
        for key in COMPAT_TOOL_MAPPING_PATH:
            if not isinstance(mapping, dict):
                mapping = {}
                break
            mapping = cast(dict[str, object], mapping).get(key, {})
        if not isinstance(mapping, dict):
            return None
        mapping_dict = cast(dict[str, object], mapping)
        return [appid for appid in appids if isinstance(mapping_dict.get(compat_mapping_key(appid)), dict)]

    def register_autosave_profile(self, configset_path: Path, profile_key: str) -> str:
        root = load_text_vdf(configset_path)
        if "controller_config" not in root:
            root = cast(TextVDFObject, OrderedDict({"controller_config": OrderedDict()}))
        controller_config = root.get("controller_config")
        if not isinstance(controller_config, OrderedDict):
            controller_config = OrderedDict()
            root["controller_config"] = controller_config
        config = cast(TextVDFObject, controller_config)
        config[profile_key] = OrderedDict({"autosave": "1"})
        return dumps_text_vdf(root)

    def render_input_layout(self, layout: ControlScheme, url: str | None = None) -> str:
        if url is None:
            return render_steam_input_layout(layout)
        return render_steam_input_layout(layout, url=url)
