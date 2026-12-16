"""Golden-file tests for generated files whose exact bytes another program reads.

Steam reads shortcuts.vdf and the Steam Input layout, Doom Runner reads options.json,
and UZDoom reads the generated config and autoexec. Each file is generated from a
fixed synthetic managed folder with a fixed clock; the temporary managed folder path
is replaced with GOLDEN_ROOT before comparison. Update the files with
`pytest --update-goldens` and say in the pull request why the output changed.
"""
from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

import pytest
from fakes import FIXED_NOW, TEST_LOGGER, FakeClock, file_workspace
from golden_support import Goldens

from doomdeck.application.doomrunner import (
    DoomRunnerLiveConfigSettings,
    doomrunner_quote_arg,
    write_doomrunner_live_config,
)
from doomdeck.application.launchers import shell_quote, write_launchers_and_manifest
from doomdeck.application.steam import (
    SteamShortcutSettings,
    add_or_update_doomrunner_shortcut,
)
from doomdeck.application.steam_input import (
    managed_steam_input_profile_path,
    write_managed_steam_input_profile,
)
from doomdeck.application.uzdoom import write_uzdoom_configs
from doomdeck.domain.models import Dirs, DoomDeckError
from doomdeck.domain.mods import PROJECT_BRUTALITY_MOD, InstalledModMetadata, ModSource
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.proton import proton_windows_path
from doomdeck.infrastructure.binary_vdf import (
    BKV_INT32,
    BKV_OBJECT,
    BKV_STRING,
    BinaryVDF,
    BKVValue,
)
from doomdeck.infrastructure.steam_library import VdfSteamLibrary

GOLDEN_ROOT = Path("/DOOMDECK_ROOT")

MANAGED_FOLDER_FILES = (
    "iwads/DOOM2.WAD",
    "iwads/DOOM.WAD",
    "iwads/freedoom1.wad",
    "mods/brutal-doom/brutal-doom.pk3",
    "mods/project-brutality/project-brutality.pk3",
    "mods/hud/simple-hud.pk3",
    "pwads/SIGIL.WAD",
    "pwads/MasterLevels/ATTACK.WAD",
    "pwads/custom_map.wad",
)

GENERATED_FILES: dict[str, Callable[[Dirs], Path]] = {
    "steam-input-layout.vdf": managed_steam_input_profile_path,
    "doomrunner-options.json": lambda dirs: dirs.doomrunner / "options.json",
    "preset-manifest.json": lambda dirs: dirs.doomrunner_config / "preset-manifest.json",
    "content-groups.json": lambda dirs: dirs.doomrunner_config / "content-groups.json",
    "uzdoom-brutal.ini": lambda dirs: dirs.uzdoom_config / "brutal" / "uzdoom.ini",
    # UZDoom reads one autoexec per control profile; each profile binds its own keys.
    **{
        f"uzdoom-{name}-autoexec.cfg": lambda dirs, name=name: dirs.uzdoom_config / name / "autoexec.cfg"
        for name in ("classic", "modern", "brutal", "project-brutality", "heretic", "hexen", "strife", "chex", "chex3")
    },
    "launcher-brutal-doom.sh": lambda dirs: dirs.launchers / "Brutal_Doom.sh",
}


def _generate_managed_folder(root: Path) -> Dirs:
    dirs = build_dirs(root)
    for relative in MANAGED_FOLDER_FILES:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic content")
    project_brutality = PROJECT_BRUTALITY_MOD.alias_path(dirs.project_brutality)
    metadata = InstalledModMetadata(
        mod=PROJECT_BRUTALITY_MOD,
        installed=project_brutality,
        source_sha256="0" * 64,
        source=ModSource.github("https://github.com/pa1nki113r/Project_Brutality/archive/0123456789abcdef.zip", "0123456789abcdef"),
        generated_at=FIXED_NOW.isoformat(timespec="seconds"),
    )
    PROJECT_BRUTALITY_MOD.metadata_path(dirs.project_brutality).write_text(json.dumps(metadata.as_json_object(), indent=2) + "\n", encoding="utf-8")

    workspace = file_workspace(dirs.backups)
    write_uzdoom_configs(dirs, workspace, TEST_LOGGER)
    manifest = write_launchers_and_manifest(dirs, None, None, workspace, TEST_LOGGER, clock=FakeClock())
    write_doomrunner_live_config(
        dirs, manifest, DoomRunnerLiveConfigSettings(), workspace, TEST_LOGGER, process_detector=lambda _patterns: False,
    )
    write_managed_steam_input_profile(dirs, workspace, VdfSteamLibrary())
    return dirs


def _json_escaped(text: str) -> str:
    return json.dumps(text)[1:-1]


def _path_forms(path: Path) -> list[str]:
    """Every spelling of `path` the generated files contain, most escaped first."""
    linux = str(path)
    windows = proton_windows_path(path)
    windows_arg = doomrunner_quote_arg(windows)[1:-1]
    return [
        _json_escaped(windows_arg),  # Doom Runner additional_args inside options.json
        _json_escaped(windows),
        windows_arg,
        windows,
        _json_escaped(linux),
        shell_quote(linux)[1:-1],  # single-quoted paths in launchers
        linux,
    ]


def _with_golden_root(text: str, root: Path) -> str:
    # An escaped form contains the plain form when the path has no special
    # characters, so the most escaped forms are replaced first.
    for actual, golden in zip(_path_forms(root), _path_forms(GOLDEN_ROOT)):
        text = text.replace(actual, golden)
    return text


@pytest.mark.parametrize("golden_name", sorted(GENERATED_FILES))
def test_generated_file_matches_golden(tmp_path: Path, goldens: Goldens, golden_name: str) -> None:
    dirs = _generate_managed_folder(tmp_path / "Doom")

    generated = GENERATED_FILES[golden_name](dirs).read_bytes().decode("utf-8")
    normalized = _with_golden_root(generated, dirs.root)

    assert not [form for form in _path_forms(tmp_path) if form in normalized]
    goldens.check_text(golden_name, normalized)


def _shortcut(fields: dict[str, BKVValue]) -> BKVValue:
    return BKVValue(BKV_OBJECT, OrderedDict(fields))


def _existing_shortcuts() -> bytes:
    """A shortcuts.vdf with a user's own shortcut and a stale DoomDeck preset shortcut."""
    return BinaryVDF.dumps(
        OrderedDict(
            shortcuts=_shortcut(
                {
                    "0": _shortcut(
                        {
                            "appid": BKVValue(BKV_INT32, -1234567890),
                            "AppName": BKVValue(BKV_STRING, "Example Game"),
                            "Exe": BKVValue(BKV_STRING, '"/opt/example/game.sh"'),
                            "StartDir": BKVValue(BKV_STRING, '"/opt/example/"'),
                            "LaunchOptions": BKVValue(BKV_STRING, "--windowed"),
                            "LastPlayTime": BKVValue(BKV_INT32, 1700000000),
                            "tags": _shortcut({"0": BKVValue(BKV_STRING, "Favorites")}),
                        }
                    ),
                    "1": _shortcut(
                        {
                            "appid": BKVValue(BKV_INT32, -987654321),
                            "appname": BKVValue(BKV_STRING, "DoomDeck - Vanilla Doom"),
                            "exe": BKVValue(BKV_STRING, '"/DOOMDECK_ROOT/launchers/Vanilla_Doom.sh"'),
                        }
                    ),
                }
            )
        )
    )


def _describe_binary_vdf(data: bytes) -> str:
    try:
        root = BinaryVDF.loads(data)
    except DoomDeckError as exc:
        return f"unparsable binary VDF: {exc}\n"
    lines: list[str] = []
    _describe_object(root, lines, 0)
    return "".join(lines)


def _describe_object(obj: OrderedDict[str, BKVValue], lines: list[str], depth: int) -> None:
    indent = "  " * depth
    for key, item in obj.items():
        if item.type_code == BKV_OBJECT:
            lines.append(f"{indent}{key!r} {{\n")
            _describe_object(item.value, lines, depth + 1)
            lines.append(f"{indent}}}\n")
        else:
            lines.append(f"{indent}{key!r} type 0x{item.type_code:02x} = {item.value!r}\n")


def test_steam_shortcuts_vdf_matches_golden(tmp_path: Path, goldens: Goldens) -> None:
    shortcuts_path = tmp_path / "userdata" / "config" / "shortcuts.vdf"
    shortcuts_path.parent.mkdir(parents=True)
    shortcuts_path.write_bytes(_existing_shortcuts())

    add_or_update_doomrunner_shortcut(
        shortcuts_path,
        build_dirs(GOLDEN_ROOT),
        SteamShortcutSettings(dry_run=False),
        file_workspace(tmp_path / "backups"),
        VdfSteamLibrary(),
        TEST_LOGGER,
        process_detector=lambda _patterns: False,
    )

    goldens.check_bytes("steam-shortcuts.vdf", shortcuts_path.read_bytes(), describe=_describe_binary_vdf)
