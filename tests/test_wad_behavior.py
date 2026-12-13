from __future__ import annotations

import logging

from doomdeck.application.wads import copy_addon_wads
from doomdeck.application.wads import find_wads_in_install, import_game_sources, score_iwad_candidate
from doomdeck.cli import build_arg_parser
from doomdeck.domain.games import GAMES
from doomdeck.domain.models import SteamInfo
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.wads import DOOMRUNNER_IWAD_DISPLAY_NAMES, IWAD_CANONICAL_NAMES, iwad_dest_name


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

    copy_addon_wads({"sigil.wad": steam_addon}, dirs, dry_run=False, logger=logging.getLogger("test"))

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
    steam = SteamInfo(None, None, None, libraries, None)

    import_game_sources(steam, [local, local / ".", tmp_path / "missing"], dirs, False, logging.getLogger("test"))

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
    steam = SteamInfo(None, None, None, [], None)
    logger = logging.getLogger("test")

    import_game_sources(steam, [first, second], dirs, False, logger)
    assert (dirs.iwads / "STRIFE1.WAD").read_bytes() == b"first"
    assert not (dirs.iwads / "VOICES.WAD").exists()

    (first / "voices.wad").write_bytes(b"first voices")
    (dirs.iwads / "voices.wad").write_bytes(b"custom voices")
    import_game_sources(steam, [first, second], dirs, False, logger)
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

    import_game_sources(SteamInfo(None, None, None, [], None), [source], dirs, False, logging.getLogger("test"))

    assert (dirs.iwads / "STRIFE1.WAD").read_bytes() == b"selected"
    assert not (dirs.iwads / "VOICES.WAD").exists()


def test_install_accepts_multiple_game_directories() -> None:
    args = build_arg_parser().parse_args(["install", "--game-dir", "/first", "--game-dir", "/second"])
    assert args.game_dir == ["/first", "/second"]
