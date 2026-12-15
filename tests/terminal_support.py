"""Stand-in terminals and ANSI helpers for tests of DoomDeck's terminal output."""
from __future__ import annotations

import io
import re
import sys
from dataclasses import dataclass

import pytest

SGR = re.compile(r"\x1b\[([0-9;]*)m")
# Variables that make rich override its terminal and color detection.
TERMINAL_OVERRIDES = ("NO_COLOR", "FORCE_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE", "COLORTERM", "COLUMNS", "LINES")
# SGR parameters that set a foreground or background color.
COLOR_PARAMETERS = {*range(30, 39), *range(40, 49), *range(90, 98), *range(100, 108)}


class TerminalStream(io.StringIO):
    """A text stream that reports itself as an interactive terminal."""

    def isatty(self) -> bool:
        return True


@dataclass
class Terminal:
    stdout: TerminalStream
    stderr: TerminalStream


def use_terminal(monkeypatch: pytest.MonkeyPatch, term: str = "xterm-256color") -> Terminal:
    """Point stdout and stderr at terminals of type `term`, with no color override in the environment."""
    for name in TERMINAL_OVERRIDES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", term)
    terminal = Terminal(TerminalStream(), TerminalStream())
    monkeypatch.setattr(sys, "stdout", terminal.stdout)
    monkeypatch.setattr(sys, "stderr", terminal.stderr)
    return terminal


def strip_styles(text: str) -> str:
    """Remove SGR style sequences, leaving the text a reader sees."""
    return SGR.sub("", text)


def sgr_parameters(text: str) -> list[set[int]]:
    """Return the parameters of each SGR sequence in `text`, in order."""
    return [{int(value) for value in match.group(1).split(";") if value} for match in SGR.finditer(text)]


def uses_color(text: str) -> bool:
    """Whether any SGR sequence in `text` sets a foreground or background color."""
    return any(parameters & COLOR_PARAMETERS for parameters in sgr_parameters(text))


def line_starting_with(output: str, prefix: str) -> str:
    """Return the first line of `output` whose visible text starts with `prefix`."""
    return next(line for line in output.splitlines() if strip_styles(line).startswith(prefix))
