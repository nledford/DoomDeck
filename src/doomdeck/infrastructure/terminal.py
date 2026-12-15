"""Styled output for an interactive terminal.

Everything here writes the same words as DoomDeck's plain output and only adds styles, so the
text a reader sees on a terminal matches what a pipe or log file receives. Callers use plain
output when `terminal_console` returns None.

rich is imported only after `terminal_console` finds a terminal, so a piped run never loads it.
"""
from __future__ import annotations

import errno
import functools
import logging
from collections.abc import Iterable
from typing import TYPE_CHECKING, TextIO

from doomdeck.domain.models import ValidationItem, ValidationLevel

if TYPE_CHECKING:
    from rich.console import Console
    from rich.progress import TaskID
    from rich.text import Text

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
    console = _console_type()(file=stream, markup=False, emoji=False, highlight=False, soft_wrap=True)
    if not console.is_terminal or console.is_dumb_terminal:
        return None
    return console


@functools.cache
def _console_type() -> type[Console]:
    """Return rich's Console, changed so that a closed terminal raises BrokenPipeError as plain output does.

    rich's default answer to a broken pipe points stdout at /dev/null and raises SystemExit(1),
    which would end an install midway instead of letting the caller report the failed write.
    """
    from rich.console import Console

    class TerminalConsole(Console):
        def on_broken_pipe(self) -> None:
            raise BrokenPipeError(errno.EPIPE, "terminal output closed")

    return TerminalConsole


def _styled(*parts: str | tuple[str, str]) -> Text:
    """Join `parts`, each plain text or a `(text, style)` pair, into one line of rich text."""
    from rich.text import Text

    return Text.assemble(*parts)


def _print_heading(console: Console, title: str) -> None:
    console.print()
    console.print(_styled((title, "bold")))
    console.print(_styled(("=" * len(title), "dim")))


def render_plan(console: Console, title: str, actions: Iterable[str]) -> None:
    """Print a plan as its title, an underline, and one `- action` line each."""
    _print_heading(console, title)
    for action in actions:
        console.print(_styled(("- ", "cyan"), action))
    console.print()


def render_validation_report(console: Console, title: str, items: Iterable[ValidationItem]) -> None:
    """Print a validation report with each `[LEVEL]` colored by its result."""
    _print_heading(console, title)
    for item in items:
        console.print(_styled((f"[{item.level.value}]", VALIDATION_LEVEL_STYLES[item.level]), " ", item.message))


class ConsoleLogHandler(logging.Handler):
    """Write each record as `LEVEL: message`, the console format of plain output, with the level styled."""

    def __init__(self, console: Console) -> None:
        super().__init__()
        self.console = console

    def emit(self, record: logging.LogRecord) -> None:
        try:
            label = (f"{record.levelname}:", LOG_LEVEL_STYLES.get(record.levelno, ""))
            self.console.print(_styled(label, " ", self.format(record)))
        except Exception:  # noqa: BLE001 - the logging.Handler.emit contract, as in StreamHandler.emit: handleError reports any formatting or write error and logging never stops the caller.
            self.handleError(record)


class TerminalDownloadProgress:
    """Show a progress bar for one download at a time; it removes the bar when the download ends."""

    _task: TaskID

    def __init__(self, console: Console) -> None:
        from rich.progress import (
            BarColumn,
            DownloadColumn,
            Progress,
            TextColumn,
            TimeRemainingColumn,
            TransferSpeedColumn,
        )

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
