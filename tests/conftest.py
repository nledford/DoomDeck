"""Shared pytest configuration."""
from __future__ import annotations

import os

import pytest
from golden_support import Goldens
from hypothesis import settings

# Property tests run derandomized by default so every run checks the same
# examples. Set HYPOTHESIS_PROFILE=explore for a longer randomized search.
# pytest-randomly's test order and random.seed() resets do not change these examples:
# a derandomized test seeds Hypothesis from a digest of the test function.
settings.register_profile("ci", derandomize=True, database=None, deadline=None, max_examples=50)
# derandomize=False is explicit: with CI set, Hypothesis's built-in "ci" profile is the default
# parent, and "explore" would otherwise inherit derandomize=True and repeat the same examples.
settings.register_profile("explore", derandomize=False, deadline=None, max_examples=1000)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-goldens",
        action="store_true",
        default=False,
        help="Rewrite the files in tests/golden/ from the generated output instead of comparing them.",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "real_process_detection: let CLI runs inspect the host's real processes instead of seeing none running",
    )


@pytest.fixture(autouse=True)
def no_programs_running(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make CLI runs see no Doom Runner or Steam process, whatever runs on the host.

    Tests that need a running program pass `process_detector` to the use case; tests marked
    `real_process_detection` keep the real detector.
    """
    if request.node.get_closest_marker("real_process_detection") is None:
        monkeypatch.setattr("doomdeck.cli.is_process_running", lambda _programs: False)


@pytest.fixture
def goldens(request: pytest.FixtureRequest) -> Goldens:
    return Goldens(bool(request.config.getoption("--update-goldens")))
