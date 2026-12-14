from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fakes import file_workspace

from doomdeck.application.wads import (
    copy_addon_wads,
    find_wads_in_install,
    import_game_sources,
    score_iwad_candidate,
)
from doomdeck.cli import build_arg_parser
from doomdeck.domain.games import GAMES
from doomdeck.domain.models import SteamInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.wads import (
    DOOMRUNNER_IWAD_DISPLAY_NAMES,
    IWAD_CANONICAL_NAMES,
    is_iwad_name,
    iwad_dest_name,
    pwad_display_name,
)


def test_iwad_destination_names_match_doom_file_conventions() -> None:
    assert iwad_dest_name("doom2.wad") == "DOOM2.WAD"


def test_iwad_candidate_scoring_prefers_rerelease_base_files(tmp_path) -> None:
    preferred = tmp_path / "rerelease" / "base" / "doom2.wad"
    lower_quality = tmp_path / "soundtrack" / "doom2.wad"
    preferred.parent.mkdir(parents=True)
    lower_quality.parent.mkdir(parents=True)
    preferred.write_bytes(b"x" * 1_000_001)
    lower_quality.write_bytes(b"x" * 1_000_001)

    assert score_iwad_candidate(preferred) > score_iwad_candidate(lower_quality)


def test_wad_discovery_separates_iwads_from_addon_wads_and_skips_support_archives(tmp_path) -> None:
    install_dir = tmp_path / "steam" / "DOOM + DOOM II"
    (install_dir / "rerelease" / "base").mkdir(parents=True)
    (install_dir / "mods").mkdir(parents=True)
    (install_dir / "support").mkdir(parents=True)
    (install_dir / "rerelease" / "base" / "doom2.wad").write_bytes(b"x" * 1_000_001)
    (install_dir / "mods" / "sigil.wad").write_bytes(b"addon")
    (install_dir / "support" / "dosbox.wad").write_bytes(b"support")
    (install_dir / "mods" / "voices.wad").write_bytes(b"companion")

    iwads, pwads = find_wads_in_install(install_dir, logging.getLogger("test"))

    assert iwads == {"doom2.wad": (install_dir / "rerelease" / "base" / "doom2.wad").resolve()}
    assert pwads == {"sigil.wad": (install_dir / "mods" / "sigil.wad").resolve()}


def test_copy_addon_wads_preserves_existing_custom_wad_with_same_name(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.pwads.mkdir(parents=True)
    steam_addon = tmp_path / "steam" / "mods" / "sigil.wad"
    steam_addon.parent.mkdir(parents=True)
    steam_addon.write_bytes(b"steam addon bytes")
    existing_custom = dirs.pwads / "SIGIL.WAD"
    existing_custom.write_bytes(b"user custom bytes")

    copy_addon_wads({"sigil.wad": steam_addon}, dirs, file_workspace(dirs.backups), logging.getLogger("test"))

    assert existing_custom.read_bytes() == b"user custom bytes"
    assert not any(dirs.backups.glob("SIGIL.WAD*"))


def test_catalog_iwads_are_recognized_and_named() -> None:
    for game in GAMES:
        for name in game.iwads:
            assert IWAD_CANONICAL_NAMES[name] == game.name
            assert DOOMRUNNER_IWAD_DISPLAY_NAMES[name] == game.name


def test_import_finds_game_apps_across_libraries_and_ignores_unrelated_wads(tmp_path) -> None:
    libraries = [tmp_path / "steam1", tmp_path / "steam2"]
    for library, appid, dirname, wad in [
        (libraries[0], "2390", "Heretic", "heretic.wad"),
        (libraries[1], "2360", "Hexen", "hexen.wad"),
        (libraries[1], "3286930", "Legacy", "chex.wad"),
        (libraries[0], "317040", "Strife", "strife1.wad"),
    ]:
        steamapps = library / "steamapps"
        game_dir = steamapps / "common" / dirname
        game_dir.mkdir(parents=True)
        (steamapps / f"appmanifest_{appid}.acf").write_text(f'"installdir" "{dirname}"')
        (game_dir / wad).write_bytes(wad.encode())
        (game_dir / "unrelated.wad").write_bytes(b"not a Doom addon")
        if appid == "317040":
            (game_dir / "voices.wad").write_bytes(b"voices")
    local = tmp_path / "local"
    local.mkdir()
    (local / "chex3.wad").write_bytes(b"chex3")
    (local / "unrelated.wad").write_bytes(b"unrelated")
    dirs = build_dirs(tmp_path / "managed")
    steam = SteamInfo(None, None, None, tuple(libraries), None)

    import_game_sources(steam, [local, local / ".", tmp_path / "missing"], dirs, file_workspace(dirs.backups), logging.getLogger("test"))

    assert {p.name for p in dirs.iwads.iterdir()} == {
        "HERETIC.WAD", "HEXEN.WAD", "CHEX.WAD", "CHEX3.WAD", "STRIFE1.WAD", "VOICES.WAD",
    }
    assert (dirs.iwads / "VOICES.WAD").read_bytes() == b"voices"
    assert not list(dirs.pwads.glob("*"))


def test_strife_companions_follow_selected_iwad_and_preserve_conflicts(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "managed")
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "strife1.wad").write_bytes(b"first")
    (second / "strife1.wad").write_bytes(b"second")
    (second / "voices.wad").write_bytes(b"wrong voices")
    steam = SteamInfo(None, None, None, (), None)
    logger = logging.getLogger("test")

    import_game_sources(steam, [first, second], dirs, file_workspace(dirs.backups, logger), logger)
    assert (dirs.iwads / "STRIFE1.WAD").read_bytes() == b"first"
    assert not (dirs.iwads / "VOICES.WAD").exists()

    (first / "voices.wad").write_bytes(b"first voices")
    (dirs.iwads / "voices.wad").write_bytes(b"custom voices")
    import_game_sources(steam, [first, second], dirs, file_workspace(dirs.backups, logger), logger)
    assert (dirs.iwads / "voices.wad").read_bytes() == b"custom voices"
    assert not (dirs.iwads / "VOICES.WAD").exists()


def test_strife_missing_selected_companion_does_not_use_other_variant(tmp_path) -> None:
    source = tmp_path / "source"
    selected = source / "rerelease"
    other = source / "other"
    selected.mkdir(parents=True)
    other.mkdir()
    (selected / "strife1.wad").write_bytes(b"selected")
    (other / "strife1.wad").write_bytes(b"other")
    (other / "voices.wad").write_bytes(b"other voices")
    dirs = build_dirs(tmp_path / "managed")

    import_game_sources(SteamInfo(None, None, None, (), None), [source], dirs, file_workspace(dirs.backups), logging.getLogger("test"))

    assert (dirs.iwads / "STRIFE1.WAD").read_bytes() == b"selected"
    assert not (dirs.iwads / "VOICES.WAD").exists()


@pytest.mark.parametrize(
    ("base", "expansion", "appid"),
    [("hexen.wad", "hexdd.wad", "2370"), ("strife1.wad", "sve.wad", "317040")],
)
def test_expansion_and_base_import_from_separate_sources_and_repeat(tmp_path, base, expansion, appid) -> None:
    library = tmp_path / "library"
    steamapps = library / "steamapps"
    expansion_dir = steamapps / "common" / "Expansion"
    expansion_dir.mkdir(parents=True)
    (steamapps / f"appmanifest_{appid}.acf").write_text('"installdir" "Expansion"')
    (expansion_dir / expansion).write_bytes(b"expansion")
    base_dir = tmp_path / "base"
    base_dir.mkdir()
    (base_dir / base).write_bytes(b"base")
    dirs = build_dirs(tmp_path / "managed")
    steam = SteamInfo(None, None, None, (library,), None)

    for _ in range(2):
        import_game_sources(steam, [base_dir], dirs, file_workspace(dirs.backups), logging.getLogger("test"))
        assert (dirs.iwads / base.upper()).read_bytes() == b"base"
        assert (dirs.iwads / expansion.upper()).read_bytes() == b"expansion"
    assert not list(dirs.pwads.glob("*"))
    assert not list(dirs.backups.glob("*"))


@pytest.mark.parametrize(
    ("base", "expansion", "base_app", "expansion_app"),
    [("hexen.wad", "hexdd.wad", "2360", "2370"),
     ("strife1.wad", "sve.wad", "317040", "317040")],
)
def test_expansions_import_from_separate_steam_libraries(tmp_path, base, expansion, base_app, expansion_app) -> None:
    libraries = [tmp_path / "one", tmp_path / "two"]
    for library, appid, wad in zip(libraries, (base_app, expansion_app), (base, expansion)):
        steamapps = library / "steamapps"
        source = steamapps / "common" / "Game"
        source.mkdir(parents=True)
        (steamapps / f"appmanifest_{appid}.acf").write_text('"installdir" "Game"')
        (source / wad).write_bytes(wad.encode())
    dirs = build_dirs(tmp_path / "managed")

    import_game_sources(SteamInfo(None, None, None, tuple(libraries), None), [], dirs, file_workspace(dirs.backups), logging.getLogger("test"))

    assert (dirs.iwads / base.upper()).read_bytes() == base.encode()
    assert (dirs.iwads / expansion.upper()).read_bytes() == expansion.encode()


@pytest.mark.parametrize("expansion", ["hexdd.wad", "sve.wad"])
def test_expansion_without_base_imports_and_preserves_existing_file(tmp_path, expansion) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / expansion).write_bytes(b"expansion")
    dirs = build_dirs(tmp_path / "managed")
    steam = SteamInfo(None, None, None, (), None)
    import_game_sources(steam, [source], dirs, file_workspace(dirs.backups), logging.getLogger("test"))
    target = dirs.iwads / expansion.upper()
    assert target.read_bytes() == b"expansion"
    target.write_bytes(b"custom")
    import_game_sources(steam, [source], dirs, file_workspace(dirs.backups), logging.getLogger("test"))
    assert target.read_bytes() == b"custom"
    assert not list(dirs.backups.glob("*"))
    assert not list(dirs.pwads.glob("*"))


@pytest.mark.parametrize("base_has_voices", [True, False])
def test_strife_voices_prefer_base_then_selected_expansion(tmp_path, base_has_voices) -> None:
    expansion = tmp_path / "expansion"
    base = tmp_path / "base"
    expansion.mkdir()
    base.mkdir()
    (expansion / "sve.wad").write_bytes(b"expansion")
    (expansion / "voices.wad").write_bytes(b"expansion voices")
    (base / "strife1.wad").write_bytes(b"base")
    if base_has_voices:
        (base / "voices.wad").write_bytes(b"base voices")
    dirs = build_dirs(tmp_path / "managed")
    steam = SteamInfo(None, None, None, (), None)

    for _ in range(2):
        import_game_sources(steam, [expansion, base], dirs, file_workspace(dirs.backups), logging.getLogger("test"))
        assert (dirs.iwads / "VOICES.WAD").read_bytes() == (
            b"base voices" if base_has_voices else b"expansion voices"
        )
    assert not list(dirs.pwads.glob("*"))


def test_strife_conflicting_expansion_does_not_supply_voices(tmp_path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "sve.wad").write_bytes(b"other expansion")
    (source / "voices.wad").write_bytes(b"other voices")
    dirs = build_dirs(tmp_path / "managed")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "sve.wad").write_bytes(b"custom expansion")

    import_game_sources(SteamInfo(None, None, None, (), None), [source], dirs, file_workspace(dirs.backups), logging.getLogger("test"))

    assert (dirs.iwads / "sve.wad").read_bytes() == b"custom expansion"
    assert not (dirs.iwads / "VOICES.WAD").exists()


def test_install_accepts_multiple_game_directories() -> None:
    args = build_arg_parser().parse_args(["install", "--game-dir", "/first", "--game-dir", "/second"])
    assert args.game_dir == ["/first", "/second"]


@pytest.mark.parametrize(
    ("name", "is_iwad"),
    [("DOOM2.WAD", True), ("doom2.wad", True), ("Doom2.Wad", True), ("SIGIL.WAD", False)],
)
def test_iwad_names_are_recognized_case_insensitively(name: str, is_iwad: bool) -> None:
    assert is_iwad_name(name) is is_iwad


@pytest.mark.parametrize(
    ("filename", "display_name"),
    [
        ("ABCDE_maps.wad", "ABCDE Maps"),
        ("ABCDEF_maps.wad", "Abcdef Maps"),
        ("my_ \tmap.wad", "My Map"),
    ],
)
def test_pwad_filenames_become_title_case_labels(filename: str, display_name: str) -> None:
    assert pwad_display_name(Path("/doom/pwads") / filename) == display_name


PWAD_ROOT = Path("/doom")
PWAD_DIR = PWAD_ROOT / "pwads"
EPISODE_WAD = PWAD_DIR / "episodes" / "e1_maps.wad"


@pytest.mark.parametrize(
    ("overrides", "root", "pwads_dir", "display_name"),
    [
        ({"PWADS\\Episodes\\E1_MAPS.WAD": "Root Relative"}, PWAD_ROOT, None, "Root Relative"),
        ({"episodes/e1_maps.wad": "PWAD Relative"}, None, PWAD_DIR, "PWAD Relative"),
        ({"episodes/e1_maps.wad": "PWAD Relative"}, Path("/elsewhere"), PWAD_DIR, "PWAD Relative"),
        ({"e1_maps.wad": "Named", "E1_MAPS.WAD": "  "}, None, None, "Named"),
        ({"other.wad": "Other"}, PWAD_ROOT, PWAD_DIR, "E1 Maps"),
    ],
    ids=["root-relative", "pwads-relative", "outside-root", "blank-override", "no-match"],
)
def test_pwad_display_name_overrides_match_relative_paths(
    overrides: dict[str, str], root: Path | None, pwads_dir: Path | None, display_name: str
) -> None:
    assert pwad_display_name(EPISODE_WAD, overrides=overrides, root=root, pwads_dir=pwads_dir) == display_name


@pytest.mark.parametrize(
    ("metadata", "display_name"),
    [
        ({"display_name": "Display", "title": "Title", "source_title": "Source", "name": "Name"}, "Display"),
        ({"display_name": " ", "title": "Title", "source_title": "Source", "name": "Name"}, "Title"),
        ({"source_title": "Source", "name": "Name"}, "Source"),
        ({"name": "Name"}, "Name"),
        ({"name": "  "}, "E1 Maps"),
    ],
)
def test_pwad_display_name_prefers_metadata_titles_in_order(metadata: dict[str, str], display_name: str) -> None:
    assert pwad_display_name(EPISODE_WAD, metadata=metadata) == display_name
