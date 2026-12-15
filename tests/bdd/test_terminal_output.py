from __future__ import annotations

import contextlib
import io
from typing import Any

import pytest
from bdd_support import FEATURES_DIR
from pytest_bdd import given, scenarios, then, when
from terminal_support import line_starting_with, strip_styles, use_terminal, uses_color

from doomdeck import cli

scenarios(str(FEATURES_DIR / "terminal_output.feature"))

LEVEL_COLORS = {"[PASS]": 32, "[WARN]": 33, "[FAIL]": 31}


def _validate_args(context: dict[str, Any]) -> list[str]:
    return ["validate", "--root", str(context["root"]), "--steam-root", str(context["steam_root"])]


def _validate_piped(context: dict[str, Any]) -> str:
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
        cli.main(_validate_args(context))
    return stdout.getvalue()


@given("the user has set NO_COLOR")
def user_has_set_no_color(bdd_context: dict[str, Any]) -> None:
    bdd_context["no_color"] = True


@when("the user runs DoomDeck validate in a terminal")
def user_runs_validate_in_terminal(bdd_context: dict[str, Any]) -> None:
    monkeypatch: pytest.MonkeyPatch = bdd_context["monkeypatch"]
    with monkeypatch.context() as patched:
        terminal = use_terminal(patched)
        if bdd_context.get("no_color"):
            patched.setenv("NO_COLOR", "1")
        cli.main(_validate_args(bdd_context))
    bdd_context["validation_output"] = terminal.stdout.getvalue()


@when("the user runs DoomDeck validate with its output piped to another program")
def user_runs_validate_piped(bdd_context: dict[str, Any]) -> None:
    bdd_context["validation_output"] = _validate_piped(bdd_context)


@then("each result in the validation report is colored by its level")
def each_result_is_colored(bdd_context: dict[str, Any]) -> None:
    output = bdd_context["validation_output"]
    for level, color in LEVEL_COLORS.items():
        line = line_starting_with(output, level)
        assert f";{color}m" in line or f"[{color}m" in line, (level, line)


@then("the validation report reads the same as when it is piped")
def report_reads_the_same_as_piped(bdd_context: dict[str, Any]) -> None:
    assert strip_styles(bdd_context["validation_output"]) == _validate_piped(bdd_context)


@then("the validation report has no color")
def report_has_no_color(bdd_context: dict[str, Any]) -> None:
    assert not uses_color(bdd_context["validation_output"])


@then("the validation report has no terminal styling")
def report_has_no_terminal_styling(bdd_context: dict[str, Any]) -> None:
    output = bdd_context["validation_output"]
    assert output.startswith("\nValidation report\n=================\n")
    assert "\x1b" not in output
