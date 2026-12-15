"""The CLI reference in docs/cli.md must list exactly the flags the CLI accepts."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from doomdeck.cli import build_arg_parser

CLI_DOCS = Path(__file__).resolve().parents[1] / "docs" / "cli.md"
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")


def _parser_flags(parser: argparse.ArgumentParser) -> set[str]:
    flags: set[str] = set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for subparser in action.choices.values():
                flags |= _parser_flags(subparser)
        else:
            flags.update(option for option in action.option_strings if option.startswith("--"))
    return flags


def _docs_reference_flags() -> set[str]:
    return set(FLAG.findall(CLI_DOCS.read_text(encoding="utf-8")))


def test_cli_docs_options_reference_lists_every_cli_flag() -> None:
    missing = _parser_flags(build_arg_parser()) - _docs_reference_flags() - {"--help"}
    assert not missing, f"CLI flags missing from the CLI reference in docs/cli.md: {sorted(missing)}"


def test_cli_docs_options_reference_lists_no_unknown_flags() -> None:
    unknown = _docs_reference_flags() - _parser_flags(build_arg_parser())
    assert not unknown, f"CLI reference in docs/cli.md names flags the CLI does not accept: {sorted(unknown)}"
