from __future__ import annotations

from pathlib import Path

import pytest

from doomdeck.domain.paths import build_dirs
from doomdeck.domain.proton import (
    build_uzdoom_launch_options,
    proton_linux_path,
    proton_quote_arg,
    proton_windows_path,
)


def test_absolute_linux_paths_are_converted_to_proton_z_drive_paths() -> None:
    assert proton_windows_path(Path("/home/deck/Games/Doom/iwads/DOOM2.WAD")) == r"Z:\home\deck\Games\Doom\iwads\DOOM2.WAD"
    assert proton_linux_path(r"Z:\home\deck\Games\Doom\iwads\DOOM2.WAD") == Path("/home/deck/Games/Doom/iwads/DOOM2.WAD")


def test_proton_launch_arguments_quote_windows_paths() -> None:
    assert proton_quote_arg(r'Z:\home\deck\Games\Doom\mods\quoted "mod".pk3') == r'"Z:\home\deck\Games\Doom\mods\quoted \"mod\".pk3"'


def test_uzdoom_launch_options_use_windows_paths_for_iwad_config_autoexec_and_mods(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    iwad = dirs.iwads / "DOOM2.WAD"
    config = dirs.uzdoom_config / "modern" / "uzdoom.ini"
    autoexec = dirs.uzdoom_config / "modern" / "autoexec.cfg"
    mod = dirs.brutal / "brutal-doom.pk3"
    preset = {
        "iwad": str(iwad),
        "files": [str(mod)],
        "config": str(config),
        "autoexec": str(autoexec),
    }

    launch_options = build_uzdoom_launch_options(preset)

    assert "-noautoload" in launch_options
    assert f"-iwad {proton_quote_arg(proton_windows_path(iwad))}" in launch_options
    assert f"-config {proton_quote_arg(proton_windows_path(config))}" in launch_options
    assert f"+exec {proton_quote_arg(proton_windows_path(autoexec))}" in launch_options
    assert f"-file {proton_quote_arg(proton_windows_path(mod))}" in launch_options


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        pytest.param("C:/Games/Doom/uzdoom.exe", r"C:\Games\Doom\uzdoom.exe", id="drive-with-forward-slashes"),
        pytest.param("iwads/DOOM2.WAD", r"iwads\DOOM2.WAD", id="relative"),
    ],
)
def test_windows_paths_use_backslashes(path: str, expected: str) -> None:
    assert proton_windows_path(path) == expected


@pytest.mark.xfail(
    strict=True,
    reason=(
        "proton_windows_path checks for a Windows drive before an absolute Linux path, so a Linux path whose "
        "first directory is named ':' is returned as '\\:\\...' instead of 'Z:\\:\\...' "
        "(src/doomdeck/domain/proton.py:11-12)"
    ),
)
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        pytest.param("/:/", "Z:\\:\\", id="directory-only"),
        pytest.param(Path("/:/Doom/DOOM2.WAD"), r"Z:\:\Doom\DOOM2.WAD", id="file"),
    ],
)
def test_linux_paths_under_a_directory_named_colon_use_the_z_drive(path: str | Path, expected: str) -> None:
    assert proton_windows_path(path) == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        pytest.param("Z:/home/deck/Doom", Path("/home/deck/Doom"), id="z-drive-with-forward-slashes"),
        pytest.param("Z:\\\\home\\deck", Path("/home/deck"), id="repeated-separator-after-drive"),
        pytest.param(r"Z:\Xbox\Doom", Path("/Xbox/Doom"), id="name-starting-with-x"),
        pytest.param(r"C:\Games\Doom", Path(r"C:\Games\Doom"), id="other-drive-unchanged"),
        pytest.param("iwads/DOOM2.WAD", Path("iwads/DOOM2.WAD"), id="relative-unchanged"),
    ],
)
def test_proton_linux_path_maps_only_z_drive_paths(path: str, expected: Path) -> None:
    assert proton_linux_path(path) == expected


def test_uzdoom_launch_options_list_arguments_in_order() -> None:
    preset = {
        "iwad": "/doom/iwads/DOOM2.WAD",
        "files": ["/doom/mods/a.pk3", "/doom/pwads/b.wad"],
        "config": "/doom/configs/uzdoom.ini",
        "autoexec": "/doom/configs/autoexec.cfg",
    }

    assert build_uzdoom_launch_options(preset) == (
        r'-noautoload -iwad "Z:\doom\iwads\DOOM2.WAD" -config "Z:\doom\configs\uzdoom.ini" '
        r'+exec "Z:\doom\configs\autoexec.cfg" -file "Z:\doom\mods\a.pk3" "Z:\doom\pwads\b.wad"'
    )


def test_uzdoom_launch_options_omit_file_without_files() -> None:
    preset = {
        "iwad": "/doom/iwads/DOOM2.WAD",
        "config": "/doom/configs/uzdoom.ini",
        "autoexec": "/doom/configs/autoexec.cfg",
    }

    assert build_uzdoom_launch_options(preset) == (
        r'-noautoload -iwad "Z:\doom\iwads\DOOM2.WAD" -config "Z:\doom\configs\uzdoom.ini" '
        r'+exec "Z:\doom\configs\autoexec.cfg"'
    )
