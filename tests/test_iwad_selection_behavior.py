"""Choosing which copy of each IWAD and add-on WAD in a game install DoomDeck imports."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from doomdeck.application.wads import (
    find_managed_iwad,
    find_wads_in_install,
    score_iwad_candidate,
)

LOGGER_NAME = "doomdeck.test.iwad_selection"
LOGGER = logging.getLogger(LOGGER_NAME)


def write_wad(path: Path, content: bytes = b"IWAD", mtime: float = 1_700_000_000.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.utime(path, (mtime, mtime))
    return path


@pytest.mark.parametrize(
    ("folders", "score"),
    [
        ((), 0),
        (("rerelease",), 50),
        (("base",), 40),
        (("DOSBox",), 10),
        (("rerelease", "base", "dosbox"), 100),
        (("base", "dosbox"), 50),
        (("soundtrack",), -100),
        (("Music",), -100),
        (("manual",), -100),
    ],
)
def test_iwad_candidates_score_by_the_folders_they_sit_in(tmp_path: Path, folders: tuple[str, ...], score: int) -> None:
    candidate = tmp_path.joinpath(*folders, "doom2.wad")

    assert score_iwad_candidate(candidate) == (score, 0.0)


@pytest.mark.parametrize(("size", "bonus"), [(1_000_000, 0), (1_000_001, 10)])
def test_iwad_candidates_larger_than_a_megabyte_score_higher(tmp_path: Path, size: int, bonus: int) -> None:
    candidate = write_wad(tmp_path / "doom2.wad", mtime=1_234.5)
    os.truncate(candidate, size)
    os.utime(candidate, (1_234.5, 1_234.5))

    assert score_iwad_candidate(candidate) == (bonus, 1_234.5)


def test_no_install_directory_has_no_wads() -> None:
    assert find_wads_in_install(None, LOGGER) == ({}, {})


def test_selection_prefers_the_best_scored_copy_then_the_newest_then_the_first_path(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_wad(tmp_path / "a" / "doom2.wad")
    best_doom2 = write_wad(tmp_path / "rerelease" / "doom2.wad")
    write_wad(tmp_path / "old" / "tnt.wad", mtime=1_000.0)
    newest_tnt = write_wad(tmp_path / "new" / "tnt.wad", mtime=2_000.0)
    # The walk meets the top-level copy first; the path order still picks the one in "a".
    write_wad(tmp_path / "plutonia.wad")
    first_plutonia = write_wad(tmp_path / "a" / "plutonia.wad")

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        iwads, addons = find_wads_in_install(tmp_path, LOGGER)

    assert iwads == {"doom2.wad": best_doom2, "tnt.wad": newest_tnt, "plutonia.wad": first_plutonia}
    assert addons == {}
    assert sorted(caplog.messages) == sorted(
        [
            f"Selected IWAD doom2.wad from {best_doom2}",
            f"Selected IWAD tnt.wad from {newest_tnt}",
            f"Selected IWAD plutonia.wad from {first_plutonia}",
        ]
    )


def test_add_on_selection_prefers_the_best_scored_copy_and_skips_game_companions(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_wad(tmp_path / "a" / "sigil.wad")
    best = write_wad(tmp_path / "rerelease" / "sigil.wad")
    write_wad(tmp_path / "voices.wad")

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        iwads, addons = find_wads_in_install(tmp_path, LOGGER)

    assert (iwads, addons) == ({}, {"sigil.wad": best})
    assert caplog.messages == [f"Selected add-on WAD sigil.wad from {best}"]


def test_add_ons_are_skipped_when_not_requested(tmp_path: Path) -> None:
    write_wad(tmp_path / "sigil.wad")

    assert find_wads_in_install(tmp_path, LOGGER, include_addons=False) == ({}, {})


def test_managed_iwad_lookup_prefers_the_upper_case_name(tmp_path: Path) -> None:
    write_wad(tmp_path / "doom2.wad")
    upper = write_wad(tmp_path / "DOOM2.WAD")

    assert find_managed_iwad(tmp_path, "doom2.wad") == upper
