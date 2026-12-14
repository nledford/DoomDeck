from __future__ import annotations

import io
import tarfile
import tempfile
import zipfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure.archives import (
    normalized_zip_member_name,
    safe_extract_tar,
    safe_extract_zip,
)

# Replaced at run time by the absolute path of a directory beside the extraction target.
OUTSIDE = "<outside>"
HOSTILE_PARTS = st.sampled_from(
    ["", ".", "..", "sub", "C:", "c:\\", "D:\\..", "..\\..", "a\\..\\..\\b", "...", "~", " ", "maps"]
)
# Every member ends in a unique file name, so no member is a directory of another member.
MEMBER_PREFIXES = st.lists(
    st.tuples(st.sampled_from(["", "/", OUTSIDE + "/"]), st.lists(HOSTILE_PARTS, max_size=5)),
    min_size=1,
    max_size=5,
)
SEPARATORS = st.sampled_from(["/", "\\"])


@contextmanager
def _sandbox() -> Generator[tuple[Path, Path, Path], None, None]:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        archive_dir = root / "archive"
        archive_dir.mkdir()
        yield root, archive_dir, root / "dest"


def _member_names(prefixes: list[tuple[str, list[str]]], separator: str, outside: Path) -> list[str]:
    names = []
    for index, (lead, parts) in enumerate(prefixes):
        lead = lead.replace(OUTSIDE, outside.as_posix())
        names.append(lead + separator.join([*parts, f"member{index}.dat"]))
    return names


def _assert_extraction_stays_inside(root: Path, dest: Path, extract: Callable[[], None]) -> None:
    try:
        extract()
    except DoomDeckError:
        assert not dest.exists() or not any(dest.iterdir()), "a rejected archive must not write any member"
    written = [path for path in root.rglob("*") if path.is_file() and not path.is_relative_to(root / "archive")]
    assert all(path.resolve().is_relative_to(dest) for path in written), written


@given(MEMBER_PREFIXES, SEPARATORS)
def test_zip_extraction_never_writes_outside_the_destination(
    prefixes: list[tuple[str, list[str]]], separator: str
) -> None:
    with _sandbox() as (root, archive_dir, dest):
        names = _member_names(prefixes, separator, root / "outside")
        archive_path = archive_dir / "mod.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            for name in names:
                archive.writestr(zipfile.ZipInfo(name), b"data")

        _assert_extraction_stays_inside(root, dest, lambda: safe_extract_zip(archive_path, dest))


@given(MEMBER_PREFIXES, SEPARATORS)
def test_tar_extraction_never_writes_outside_the_destination(
    prefixes: list[tuple[str, list[str]]], separator: str
) -> None:
    with _sandbox() as (root, archive_dir, dest):
        names = _member_names(prefixes, separator, root / "outside")
        archive_path = archive_dir / "backup.tar"
        with tarfile.open(archive_path, "w") as archive:
            for name in names:
                info = tarfile.TarInfo(name)
                info.size = 4
                archive.addfile(info, io.BytesIO(b"data"))

        def extract() -> None:
            with tarfile.open(archive_path) as archive:
                safe_extract_tar(archive, dest)

        _assert_extraction_stays_inside(root, dest, extract)


@given(st.lists(st.one_of(HOSTILE_PARTS, st.text(max_size=4)), max_size=6), SEPARATORS, st.none() | HOSTILE_PARTS)
def test_normalized_zip_member_names_are_relative_without_traversal(
    parts: list[str], separator: str, prefix: str | None
) -> None:
    normalized = normalized_zip_member_name(separator.join(parts), prefix)

    if normalized is not None:
        normalized_parts = normalized.split("/")
        assert "\\" not in normalized
        assert all(part not in {"", ".", ".."} for part in normalized_parts)
