from __future__ import annotations

import runpy
import sys

import pytest


def test_python_m_doomdeck_help_lists_subcommands(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["doomdeck", "--help"])

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("doomdeck", run_name="__main__", alter_sys=True)

    assert exit_info.value.code == 0
    usage = capsys.readouterr().out
    for subcommand in ("install", "install-wads", "validate", "backup", "clean", "restore", "self-update"):
        assert subcommand in usage
