"""Shared pytest configuration."""
from __future__ import annotations

import difflib
import os
from collections.abc import Callable
from pathlib import Path

import pytest
from hypothesis import settings

# Property tests run derandomized by default so every run checks the same
# examples. Set HYPOTHESIS_PROFILE=explore for a longer randomized search.
settings.register_profile("ci", derandomize=True, database=None, deadline=None, max_examples=50)
settings.register_profile("explore", deadline=None, max_examples=1000)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))

GOLDEN_DIR = Path(__file__).parent / "golden"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-goldens",
        action="store_true",
        default=False,
        help="Rewrite the files in tests/golden/ from the generated output instead of comparing them.",
    )


def hex_dump(data: bytes) -> str:
    lines = []
    for offset in range(0, len(data), 16):
        chunk = data[offset:offset + 16]
        text = "".join(chr(byte) if 0x20 <= byte < 0x7F else "." for byte in chunk)
        lines.append(f"{offset:08x}  {chunk.hex(' '):<47}  {text}\n")
    return "".join(lines)


def _unified_diff(name: str, expected: str, actual: str) -> str:
    return "".join(
        difflib.unified_diff(
            expected.splitlines(keepends=True),
            actual.splitlines(keepends=True),
            fromfile=f"tests/golden/{name}",
            tofile="generated",
        )
    )


class Goldens:
    """Compare generated output with a file in tests/golden/, or rewrite it with --update-goldens."""

    def __init__(self, update: bool) -> None:
        self.update = update

    def check_text(self, name: str, actual: str) -> None:
        expected_text = self._expected(name, actual.encode("utf-8")).decode("utf-8")
        if actual != expected_text:
            pytest.fail(self._mismatch(name, _unified_diff(name, expected_text, actual)), pytrace=False)

    def check_bytes(self, name: str, actual: bytes, describe: Callable[[bytes], str] = hex_dump) -> None:
        """Compare bytes; on a mismatch show a diff of `describe` output, or of a hex dump if that matches."""
        expected = self._expected(name, actual)
        if actual == expected:
            return
        diff = _unified_diff(name, describe(expected), describe(actual))
        if not diff:
            diff = _unified_diff(name, hex_dump(expected), hex_dump(actual))
        pytest.fail(self._mismatch(name, diff), pytrace=False)

    def _expected(self, name: str, actual: bytes) -> bytes:
        path = GOLDEN_DIR / name
        if self.update:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(actual)
            # A rewrite compares nothing, so it must not report a pass.
            pytest.skip(f"rewrote tests/golden/{name}")
        if not path.exists():
            pytest.fail(f"Missing golden file tests/golden/{name}; create it with `pytest --update-goldens`.", pytrace=False)
        return path.read_bytes()

    @staticmethod
    def _mismatch(name: str, diff: str) -> str:
        return (
            f"Generated output differs from tests/golden/{name}.\n"
            "If the change is intended, rerun with --update-goldens and say in the pull request why the output changed.\n"
            f"{diff}"
        )


@pytest.fixture
def goldens(request: pytest.FixtureRequest) -> Goldens:
    return Goldens(bool(request.config.getoption("--update-goldens")))
