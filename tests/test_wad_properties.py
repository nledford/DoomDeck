from __future__ import annotations

from pathlib import Path

from hypothesis import assume, given
from hypothesis import strategies as st

from doomdeck.domain.wads import (
    IWAD_CANONICAL_NAMES,
    PWAD_CURATED_DISPLAY_NAMES,
    WAD_COPY_EXCLUDES,
    clean_pwad_filename,
    is_excluded_wad_name,
    is_iwad_name,
    iwad_dest_name,
    pwad_display_name,
)

ASCII_NAME_CHARS = st.characters(min_codepoint=32, max_codepoint=126, blacklist_characters="/\\")
ASCII_NAMES = st.text(ASCII_NAME_CHARS, min_size=1, max_size=16)
WAD_EXTENSIONS = st.sampled_from([".wad", ".WAD", ".pk3", ".zip", ""])


def _with_case_flips(names: list[str]) -> st.SearchStrategy[str]:
    return st.builds(
        lambda name, flips: "".join(char.swapcase() if flip else char for char, flip in zip(name, flips)),
        st.sampled_from(sorted(names)),
        st.lists(st.booleans(), min_size=32, max_size=32),
    )


@given(_with_case_flips(list(IWAD_CANONICAL_NAMES)))
def test_known_iwad_names_match_in_any_ascii_case(name: str) -> None:
    assert is_iwad_name(name)
    assert is_iwad_name(iwad_dest_name(name.lower()))


@given(_with_case_flips(list(WAD_COPY_EXCLUDES)))
def test_excluded_wad_names_match_in_any_ascii_case(name: str) -> None:
    assert is_excluded_wad_name(name)


@given(ASCII_NAMES)
def test_wad_name_classification_ignores_ascii_case(name: str) -> None:
    assert is_iwad_name(name) == is_iwad_name(name.swapcase())
    assert is_excluded_wad_name(name) == is_excluded_wad_name(name.swapcase())


@given(_with_case_flips(list(PWAD_CURATED_DISPLAY_NAMES)))
def test_curated_pwad_labels_match_in_any_case(name: str) -> None:
    assert pwad_display_name(Path("/pwads") / name) == PWAD_CURATED_DISPLAY_NAMES[name.lower()]


@given(st.lists(st.from_regex(r"[A-Za-z0-9_-]{1,8}", fullmatch=True), min_size=1, max_size=3), st.booleans())
def test_display_name_overrides_ignore_case_and_separator_style(parts: list[str], backslashes: bool) -> None:
    root = Path("/doom")
    wad_path = root.joinpath(*parts[:-1], parts[-1] + ".wad")
    key = ("\\" if backslashes else "/").join([*parts[:-1], parts[-1] + ".wad"]).swapcase()

    assert pwad_display_name(wad_path, overrides={key: " Custom Label "}, root=root) == "Custom Label"


@given(ASCII_NAMES, WAD_EXTENSIONS)
def test_clean_pwad_labels_are_stable_when_cleaned_again(stem: str, extension: str) -> None:
    name = stem + extension
    assume(name not in {".", ".."})
    label = clean_pwad_filename(Path(name))

    assert label
    assert clean_pwad_filename(Path(label)) == label
