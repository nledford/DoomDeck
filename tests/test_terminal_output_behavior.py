"""DoomDeck styles its output only on an interactive terminal; pipes, logs, and downloads see what they always did."""
from __future__ import annotations

import contextlib
import hashlib
import io
import logging
import re
import subprocess
import sys
from collections.abc import Generator
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import patch

import pytest
from terminal_support import (
    Terminal,
    TerminalStream,
    line_starting_with,
    strip_styles,
    use_terminal,
    uses_color,
)
from test_download_behavior import fake_header_urlopen, fake_urlopen

from doomdeck import cli
from doomdeck.domain.graphics import HardwareInfo
from doomdeck.domain.models import DoomDeckError
from doomdeck.infrastructure import downloads
from doomdeck.infrastructure.downloads import HttpDownloader, download_url

# Captured from `doomdeck install --dry-run --skip-downloads --skip-steam-shortcut --device deck`
# before terminal styling existed; piped output must stay byte for byte the same.
PIPED_INSTALL_PLAN = """
Planned install actions
=======================
- Create/update managed layout under {root}
- Linux environment check: SteamOS test fixture
- Device profile: deck (Explicit device selection: deck)
- Detect Steam root: not found
- Detect Steam DOOM + DOOM II app 2280: not found
- Install or reuse Windows Doom Runner for Proton
- Install or reuse Windows UZDoom for Proton
- Copy user-owned game IWADs from Steam and supplied game directories into the managed tree
- Create UZDoom classic/modern/modded config templates and Steam launch metadata
- Generate a Steam Deck Steam Input profile
- Check/update Brutal Doom from ModDB or install a supplied .pk3/.zip
- Check/update Project Brutality from GitHub and add a Doom Runner preset
- Generate Doom Runner options.json copies, setup guide, and stable preset manifest
- Display detection unavailable
- GPU detection unavailable
- Detected displays and GPUs may differ from the monitor and GPU Steam/Proton uses
- Recommended graphics: deck (Steam Deck detected; docked displays can still use native resolution)
- Selected graphics: deck; resolution native / game default; FPS preset default; Doom Runner monitor index 0
- Apply graphics settings

"""

# Captured from `doomdeck validate --dry-run` on a missing managed folder before terminal styling existed.
PIPED_VALIDATION_REPORT = """
Validation report
=================
[PASS] Device profile: deck ({device_evidence})
[PASS] SteamOS test fixture
[FAIL] Required path exists: {root}
[FAIL] Required path exists: {root}/iwads
[FAIL] Required path exists: {root}/launchers
[FAIL] Required path exists: {root}/configs
[FAIL] Required path exists: {root}/docs
[FAIL] Windows Doom Runner executable exists: {root}/tools/doomrunner/DoomRunner.exe
[FAIL] Windows UZDoom executable exists: {root}/source-ports/uzdoom/uzdoom.exe
[FAIL] No IWADs found in {root}/iwads
[WARN] No add-on WADs found in {root}/pwads
[WARN] Brutal Doom alias exists for Brutal presets: {root}/mods/brutal-doom/brutal-doom.pk3
[WARN] Project Brutality alias exists for Project Brutality preset: {root}/mods/project-brutality/project-brutality.pk3
[FAIL] Preset manifest missing: {root}/configs/doomrunner/preset-manifest.json
[FAIL] classic UZDoom autoexec missing: {root}/configs/uzdoom/classic/autoexec.cfg
[FAIL] classic UZDoom ini missing: {root}/configs/uzdoom/classic/uzdoom.ini
[FAIL] modern UZDoom autoexec missing: {root}/configs/uzdoom/modern/autoexec.cfg
[FAIL] modern UZDoom ini missing: {root}/configs/uzdoom/modern/uzdoom.ini
[FAIL] brutal UZDoom autoexec missing: {root}/configs/uzdoom/brutal/autoexec.cfg
[FAIL] brutal UZDoom ini missing: {root}/configs/uzdoom/brutal/uzdoom.ini
[FAIL] project-brutality UZDoom autoexec missing: {root}/configs/uzdoom/project-brutality/autoexec.cfg
[FAIL] project-brutality UZDoom ini missing: {root}/configs/uzdoom/project-brutality/uzdoom.ini
[FAIL] DoomDeck Steam Input profile missing: {root}/configs/steam-input/doomrunner/controller_neptune.vdf
[FAIL] Doom Runner generated options missing: {root}/tools/doomrunner/options.json
[WARN] Steam root not detected
[PASS] Optional Steam DOOM + DOOM II app 2280 not detected
[WARN] Steam shortcuts.vdf does not exist yet or Steam user was not detected
[WARN] No backups found yet in {root}/backups; this is normal before the first replacement or Steam shortcut update
"""

DOWNLOAD_URL = "https://example.test/file.pk3"
LOG_FILE_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} (DEBUG|INFO|WARNING|ERROR) \S")


@dataclass
class Output:
    exit_code: int
    stdout: str
    stderr: str


@dataclass
class RecordingProgress:
    """Record what a download reports to its progress observer."""

    events: list[tuple[str, object]] = field(default_factory=list)

    def start(self, name: str, total: int | None) -> None:
        self.events.append(("start", (name, total)))

    def advance(self, size: int) -> None:
        self.events.append(("advance", size))

    def finish(self) -> None:
        self.events.append(("finish", None))

    def advanced_bytes(self) -> int:
        return sum(size for kind, size in self.events if kind == "advance" and isinstance(size, int))


@pytest.fixture(autouse=True)
def fixed_host(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the plan and report independent of the host's SteamOS markers and hardware."""
    monkeypatch.setattr(cli, "detect_steamos", lambda: (True, "SteamOS test fixture"))
    monkeypatch.setattr("doomdeck.application.graphics.detect_hardware", lambda: HardwareInfo())


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "Doom"


def install_plan_args(root: Path) -> list[str]:
    return [
        "install", "--dry-run", "--skip-downloads", "--skip-steam-shortcut", "--device", "deck",
        "--root", str(root), "--steam-root", str(root.parent / "Steam"),
    ]


def validate_args(root: Path, *extra: str) -> list[str]:
    return ["validate", *extra, "--root", str(root), "--steam-root", str(root.parent / "Steam")]


def run_piped(argv: list[str]) -> Output:
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = cli.main(argv)
    return Output(exit_code, stdout.getvalue(), stderr.getvalue())


def run_in(terminal: Terminal, argv: list[str]) -> Output:
    return Output(cli.main(argv), terminal.stdout.getvalue(), terminal.stderr.getvalue())


def expected_report(root: Path, device_evidence: str) -> str:
    return PIPED_VALIDATION_REPORT.format(root=root, device_evidence=device_evidence)


@contextlib.contextmanager
def serving(payload: bytes, headers: dict[str, str] | None = None) -> Generator[None, None, None]:
    opener = fake_header_urlopen(payload, headers) if headers is not None else fake_urlopen(payload)
    with patch("doomdeck.infrastructure.downloads._open_url", side_effect=opener):
        yield


def download_through_cli(dest: Path, payload: bytes) -> Path:
    """Download `payload` the way an install does: with the console logger and downloader the CLI builds."""
    logger = cli.configure_console_logging(verbose=False)
    with serving(payload, {"Content-Length": str(len(payload))}):
        return cli.build_upstream_sources(logger, dry_run=False).downloader.download(
            DOWNLOAD_URL, dest, allowed_hosts={"example.test"}
        )


def test_piped_install_dry_run_prints_the_plan_and_report_unchanged(root: Path) -> None:
    output = run_piped(install_plan_args(root))

    assert output.exit_code == 1
    assert output.stdout == PIPED_INSTALL_PLAN.format(root=root) + expected_report(root, "Explicit device selection: deck")
    assert output.stderr.startswith(f"INFO: Dry run: no log file will be written\nINFO: Create directory: {root}\n")
    assert "\x1b" not in output.stderr


def test_piped_validate_prints_the_report_and_log_unchanged(root: Path) -> None:
    output = run_piped(validate_args(root, "--dry-run"))

    assert output.exit_code == 1
    assert output.stdout == expected_report(root, "legacy installation")
    assert output.stderr == "INFO: Dry run: no log file will be written\n"


def test_piped_download_logs_one_plain_line_and_no_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stderr = io.StringIO()
    monkeypatch.setattr("sys.stderr", stderr)
    dest = tmp_path / "file.pk3"

    download_through_cli(dest, b"x" * 5000)

    assert stderr.getvalue() == f"INFO: Download: {DOWNLOAD_URL} -> {dest}\n"


def test_a_piped_run_does_not_load_rich(root: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-X", "importtime", "-m", "doomdeck", *validate_args(root, "--dry-run")],
        capture_output=True,
        text=True,
        check=False,
    )

    imported = {line.rsplit("|", 1)[-1].strip() for line in result.stderr.splitlines() if line.startswith("import time:")}
    assert "doomdeck.cli" in imported
    assert sorted(name for name in imported if name == "rich" or name.startswith("rich.")) == []


def test_a_dumb_terminal_gets_the_piped_output(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = use_terminal(monkeypatch, term="dumb")

    output = run_in(terminal, validate_args(root, "--dry-run"))

    assert output.stdout == expected_report(root, "legacy installation")
    assert output.stderr == "INFO: Dry run: no log file will be written\n"


def test_terminal_plan_and_report_are_styled_and_read_the_same(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    piped = run_piped(install_plan_args(root))
    terminal = use_terminal(monkeypatch)

    output = run_in(terminal, install_plan_args(root))

    assert output.exit_code == piped.exit_code
    assert "\x1b[" in output.stdout
    assert strip_styles(output.stdout) == piped.stdout
    assert strip_styles(output.stderr) == piped.stderr


@pytest.mark.parametrize(
    ("level", "color"),
    [("[PASS]", 32), ("[WARN]", 33), ("[FAIL]", 31)],
)
def test_terminal_report_colors_each_result_by_level(
    root: Path, monkeypatch: pytest.MonkeyPatch, level: str, color: int
) -> None:
    terminal = use_terminal(monkeypatch)

    output = run_in(terminal, validate_args(root, "--dry-run"))

    line = line_starting_with(output.stdout, level)
    assert f";{color}m" in line or f"[{color}m" in line


def test_terminal_log_lines_style_the_level(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = use_terminal(monkeypatch)

    output = run_in(terminal, install_plan_args(root))

    warning = line_starting_with(output.stderr, "WARNING: No supported game IWADs")
    assert uses_color(warning)
    assert strip_styles(warning) == "WARNING: No supported game IWADs found in Steam or supplied game directories."


def test_no_color_keeps_the_terminal_output_free_of_color(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    piped = run_piped(install_plan_args(root))
    terminal = use_terminal(monkeypatch)
    monkeypatch.setenv("NO_COLOR", "1")

    output = run_in(terminal, install_plan_args(root))

    assert not uses_color(output.stdout)
    assert not uses_color(output.stderr)
    assert strip_styles(output.stdout) == piped.stdout


class ClosedTerminal(TerminalStream):
    """A terminal whose reader has gone away, as when the user closes the window or the pager quits."""

    def write(self, _text: str) -> int:
        raise BrokenPipeError("terminal closed")


def test_a_failed_terminal_log_write_is_reported_and_does_not_stop_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    use_terminal(monkeypatch)
    monkeypatch.setattr(sys, "stderr", ClosedTerminal())
    logger = cli.configure_console_logging(verbose=False)
    report = io.StringIO()
    monkeypatch.setattr(sys, "stderr", report)

    try:
        logger.warning("first")
        logger.warning("second")
    finally:
        # The handlers write to the closed terminal; don't leave them for later tests.
        for handler in list(logger.handlers):
            logger.removeHandler(handler)

    assert report.getvalue().count("--- Logging error ---") == 2


def test_log_file_stays_plain_when_the_console_is_a_terminal(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root.mkdir()
    terminal = use_terminal(monkeypatch)

    run_in(terminal, validate_args(root))

    [log_file] = (root / "logs").iterdir()
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert lines
    assert all(LOG_FILE_LINE.match(line) for line in lines), lines
    assert uses_color(terminal.stderr.getvalue())


def test_terminal_download_shows_a_progress_bar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = use_terminal(monkeypatch)
    dest = tmp_path / "file.pk3"

    download_through_cli(dest, b"x" * 5000)

    shown = terminal.stderr.getvalue()
    assert "━" in shown
    assert "file.pk3" in strip_styles(shown).split(f"-> {dest}", 1)[1]
    assert dest.read_bytes() == b"x" * 5000


def test_terminal_progress_shows_bracketed_names_as_written_and_keeps_working(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    terminal = use_terminal(monkeypatch)
    downloader = cli.build_downloader(cli.configure_console_logging(verbose=False))
    names = ["[bold]x.zip", "[link=mailto:a@b.example]y.zip", "after.zip"]

    for name in names:
        with serving(b"x" * 5000, {"Content-Length": "5000"}):
            downloader.download(DOWNLOAD_URL, tmp_path / name, allowed_hosts={"example.test"})

    shown = terminal.stderr.getvalue()
    for name in names:
        assert (tmp_path / name).read_bytes() == b"x" * 5000
        assert name in strip_styles(shown).split(f"-> {tmp_path / name}", 1)[1]
    assert "\x1b]8;" not in shown


def test_download_progress_counts_every_byte_and_leaves_the_file_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(downloads, "DOWNLOAD_CHUNK_SIZE", 4)
    payload = b"downloaded bytes"
    progress = RecordingProgress()

    with serving(payload, {"Content-Length": str(len(payload))}):
        downloaded = download_url(
            DOWNLOAD_URL,
            tmp_path / "file.pk3",
            dry_run=False,
            logger=logging.getLogger("test"),
            allowed_hosts={"example.test"},
            expected_size=len(payload),
            expected_sha256=hashlib.sha256(payload).hexdigest(),
            progress=progress,
        )

    assert downloaded.read_bytes() == payload
    assert progress.events == [
        ("start", ("file.pk3", len(payload))),
        ("advance", 4),
        ("advance", 4),
        ("advance", 4),
        ("advance", 4),
        ("finish", None),
    ]


def test_download_progress_has_no_total_without_a_content_length(tmp_path: Path) -> None:
    progress = RecordingProgress()

    with serving(b"downloaded bytes"):
        HttpDownloader(logging.getLogger("test"), "test-agent", progress=progress).download(
            DOWNLOAD_URL, tmp_path / "file.pk3", allowed_hosts={"example.test"}
        )

    assert progress.events[0] == ("start", ("file.pk3", None))
    assert progress.advanced_bytes() == len(b"downloaded bytes")
    assert progress.events[-1] == ("finish", None)


def test_download_progress_finishes_when_the_download_is_rejected(tmp_path: Path) -> None:
    progress = RecordingProgress()
    dest = tmp_path / "file.pk3"

    with serving(b"too many bytes"), pytest.raises(DoomDeckError, match="exceeds maximum allowed size"):
        download_url(
            DOWNLOAD_URL,
            dest,
            dry_run=False,
            logger=logging.getLogger("test"),
            allowed_hosts={"example.test"},
            expected_size=3,
            progress=progress,
        )

    assert progress.events[-1] == ("finish", None)
    assert not dest.exists()
    assert not (tmp_path / "file.pk3.tmp").exists()


def test_a_dry_run_download_reports_no_progress(tmp_path: Path) -> None:
    progress = RecordingProgress()

    HttpDownloader(logging.getLogger("test"), "test-agent", dry_run=True, progress=progress).download(
        DOWNLOAD_URL, tmp_path / "file.pk3", allowed_hosts={"example.test"}
    )

    assert progress.events == []
