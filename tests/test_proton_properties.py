from __future__ import annotations

import string
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from doomdeck.application.proton import proton_linux_path, proton_windows_path

# Wine's Z: drive cannot represent a backslash inside a Linux file name, so names exclude it.
PATH_SEGMENTS = st.text(
    st.characters(blacklist_categories=("Cs",), blacklist_characters="/\\\x00"),
    min_size=1,
    max_size=10,
)
ABSOLUTE_POSIX_PATHS = st.lists(PATH_SEGMENTS, max_size=6).map(lambda parts: Path("/", *parts))
WINDOWS_DRIVE_PATHS = st.builds(
    lambda drive, rest: f"{drive}:\\{rest}",
    st.sampled_from(string.ascii_letters),
    st.text(st.characters(blacklist_categories=("Cs",), blacklist_characters="/\x00"), max_size=20),
)


@given(ABSOLUTE_POSIX_PATHS)
def test_absolute_linux_paths_round_trip_through_the_z_drive(path: Path) -> None:
    windows_path = proton_windows_path(path)

    assert windows_path.startswith("Z:\\")
    assert "/" not in windows_path
    assert proton_linux_path(windows_path) == path


@given(WINDOWS_DRIVE_PATHS)
def test_windows_drive_paths_pass_through_unchanged(path: str) -> None:
    assert proton_windows_path(path) == path
