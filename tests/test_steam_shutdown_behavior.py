"""Asking the Steam client to shut down before DoomDeck edits Steam files."""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from doomdeck.application.steam import shutdown_steam

LOGGER_NAME = "doomdeck.test.steam_shutdown"
LOGGER = logging.getLogger(LOGGER_NAME)
SHUTDOWN_WAIT_SECONDS = 8


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    recorded: list[float] = []
    monkeypatch.setattr(time, "sleep", recorded.append)
    return recorded


def path_with_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *names: str) -> Path:
    """Put noisy, failing stand-ins for the Steam commands on PATH; each records its arguments."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in names:
        script = bin_dir / name
        script.write_text(
            f'#!/bin/sh\necho "$@" > "{tmp_path}/{name}.args"\necho to-stdout\necho to-stderr >&2\nexit 3\n',
            encoding="utf-8",
        )
        script.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    return tmp_path


@pytest.mark.parametrize("command", ["steam", "steam-runtime"])
def test_shutdown_runs_the_first_steam_command_found_quietly_and_waits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    sleeps: list[float],
    command: str,
) -> None:
    calls = path_with_commands(tmp_path, monkeypatch, command)

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        shutdown_steam(LOGGER, dry_run=False)

    assert (calls / f"{command}.args").read_text(encoding="utf-8") == "-shutdown\n"
    assert capfd.readouterr() == ("", "")
    assert sleeps == [SHUTDOWN_WAIT_SECONDS]
    assert caplog.messages == ["Request Steam shutdown"]


def test_shutdown_prefers_steam_over_steam_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
) -> None:
    calls = path_with_commands(tmp_path, monkeypatch, "steam", "steam-runtime")

    shutdown_steam(LOGGER, dry_run=False)

    assert (calls / "steam.args").exists()
    assert not (calls / "steam-runtime.args").exists()
    assert sleeps == [SHUTDOWN_WAIT_SECONDS]


def test_shutdown_without_a_steam_command_asks_the_user_to_close_steam(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, sleeps: list[float]
) -> None:
    path_with_commands(tmp_path, monkeypatch)

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        shutdown_steam(LOGGER, dry_run=False)

    assert sleeps == []
    assert caplog.messages == [
        "Request Steam shutdown",
        "Steam command not found; close Steam manually before modifying Steam shortcut and compatibility files",
    ]


def test_dry_run_shutdown_only_reports_the_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, sleeps: list[float]
) -> None:
    calls = path_with_commands(tmp_path, monkeypatch, "steam")

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        shutdown_steam(LOGGER, dry_run=True)

    assert not (calls / "steam.args").exists()
    assert sleeps == []
    assert caplog.messages == ["Request Steam shutdown"]
