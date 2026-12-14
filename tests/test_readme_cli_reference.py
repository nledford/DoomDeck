"""The README options reference must list exactly the flags the CLI accepts."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from doomdeck.cli import build_arg_parser

README = Path(__file__).resolve().parents[1] / "README.md"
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


def _readme_reference_flags() -> set[str]:
    text = README.read_text(encoding="utf-8")
    reference = text[text.index("\n## Commands\n") : text.index("\n## Steam notes\n")]
    return set(FLAG.findall(reference))


def test_readme_options_reference_lists_every_cli_flag() -> None:
    missing = _parser_flags(build_arg_parser()) - _readme_reference_flags() - {"--help"}
    assert not missing, f"CLI flags missing from the README options reference: {sorted(missing)}"


def test_readme_options_reference_lists_no_unknown_flags() -> None:
    unknown = _readme_reference_flags() - _parser_flags(build_arg_parser())
    assert not unknown, f"README options reference names flags the CLI does not accept: {sorted(unknown)}"
