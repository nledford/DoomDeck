"""Styled output for an interactive terminal.

Everything here writes the same words as DoomDeck's plain output and only adds styles, so the
text a reader sees on a terminal matches what a pipe or log file receives. Callers use plain
output when `terminal_console` returns None.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import TextIO

from rich.console import Console
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TaskID,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)
from rich.text import Text

from doomdeck.domain.models import ValidationItem, ValidationLevel

LOG_LEVEL_STYLES = {
    logging.DEBUG: "dim",
    logging.INFO: "cyan",
    logging.WARNING: "bold yellow",
    logging.ERROR: "bold red",
    logging.CRITICAL: "bold white on red",
}
VALIDATION_LEVEL_STYLES = {
    ValidationLevel.PASS: "bold green",
    ValidationLevel.WARN: "bold yellow",
    ValidationLevel.FAIL: "bold red",
}


def terminal_console(stream: TextIO) -> Console | None:
    """Return a console that styles `stream`, or None when `stream` should get plain text.

    Only an interactive terminal that is not dumb gets styles. Checking `isatty` first keeps
    FORCE_COLOR and similar variables from styling a pipe. rich itself drops color when NO_COLOR
    is set. Markup and highlighting are off, so text such as `[FAIL]` or a path prints as given,
    and soft wrapping leaves long paths unbroken for copying.
    """
    if not stream.isatty():
        return None
    console = Console(file=stream, markup=False, emoji=False, highlight=False, soft_wrap=True)
    if not console.is_terminal or console.is_dumb_terminal:
        return None
    return console


def _print_heading(console: Console, title: str) -> None:
    console.print()
    console.print(Text(title, style="bold"))
    console.print(Text("=" * len(title), style="dim"))


def render_plan(console: Console, title: str, actions: Iterable[str]) -> None:
    """Print a plan as its title, an underline, and one `- action` line each."""
    _print_heading(console, title)
    for action in actions:
        console.print(Text.assemble(("- ", "cyan"), action))
    console.print()


def render_validation_report(console: Console, title: str, items: Iterable[ValidationItem]) -> None:
    """Print a validation report with each `[LEVEL]` colored by its result."""
    _print_heading(console, title)
    for item in items:
        console.print(Text.assemble((f"[{item.level.value}]", VALIDATION_LEVEL_STYLES[item.level]), " ", item.message))


class ConsoleLogHandler(logging.Handler):
    """Write each record as `LEVEL: message`, the console format of plain output, with the level styled."""

    def __init__(self, console: Console) -> None:
        super().__init__()
        self.console = console

    def emit(self, record: logging.LogRecord) -> None:
        label = Text(f"{record.levelname}:", style=LOG_LEVEL_STYLES.get(record.levelno, ""))
        self.console.print(Text.assemble(label, " ", self.format(record)))


class TerminalDownloadProgress:
    """Show a progress bar for one download at a time; it removes the bar when the download ends."""

    _task: TaskID

    def __init__(self, console: Console) -> None:
        self._progress = Progress(
            TextColumn("{task.description}", markup=False),
            BarColumn(),
            DownloadColumn(),
            TransferSpeedColumn(),
            TimeRemainingColumn(),
            console=console,
            transient=True,
        )

    def start(self, name: str, total: int | None) -> None:
        self._task = self._progress.add_task(name, total=total)
        self._progress.start()

    def advance(self, size: int) -> None:
        self._progress.advance(self._task, size)

    def finish(self) -> None:
        self._progress.stop()
        self._progress.remove_task(self._task)
