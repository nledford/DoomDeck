"""Readers for the project's own configuration files, shared by the policy tests."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS_DIR = PROJECT_ROOT / ".github" / "workflows"
ACTIONS_DIR = PROJECT_ROOT / ".github" / "actions"


def pyproject() -> dict[str, Any]:
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)


def workflow(name: str) -> dict[str, Any]:
    """Parse a workflow with BaseLoader: every scalar stays a string and the `on` key stays `on`."""
    text = (WORKFLOWS_DIR / name).read_text(encoding="utf-8")
    return cast(dict[str, Any], yaml.load(text, Loader=yaml.BaseLoader))


def workflow_names() -> list[str]:
    return sorted(path.name for path in WORKFLOWS_DIR.glob("*.yml"))


def local_action(name: str) -> dict[str, Any]:
    """Parse the local composite action `.github/actions/<name>/action.yml` like a workflow."""
    text = (ACTIONS_DIR / name / "action.yml").read_text(encoding="utf-8")
    return cast(dict[str, Any], yaml.load(text, Loader=yaml.BaseLoader))


def local_action_names() -> list[str]:
    return sorted(path.parent.name for path in ACTIONS_DIR.glob("*/action.yml"))


LOCAL_ACTION_PREFIX = "./.github/actions/"
# The one form of step condition the local actions use: `${{ inputs.<name> == '<value>' }}`.
INPUT_CONDITION = re.compile(r"^\$\{\{\s*inputs\.([A-Za-z0-9_-]+)\s*==\s*'([^']*)'\s*\}\}$")


def local_action_name(step: dict[str, Any]) -> str | None:
    uses = step.get("uses", "")
    return uses.removeprefix(LOCAL_ACTION_PREFIX) if uses.startswith(LOCAL_ACTION_PREFIX) else None


def job_steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a job's steps with each local composite action replaced by the steps it runs.

    An action step whose condition compares an input with a value is left out when the job's
    `with:` value, or the input's default, does not match. Any other condition counts as running.
    """
    steps: list[dict[str, Any]] = []
    for step in job.get("steps", []):
        name = local_action_name(step)
        if name is None:
            steps.append(step)
            continue
        action = local_action(name)
        given = {key: spec.get("default", "") for key, spec in action.get("inputs", {}).items()}
        given.update(step.get("with", {}))
        for action_step in job_steps(action["runs"]):
            condition = INPUT_CONDITION.match(action_step.get("if", ""))
            if condition is None or given.get(condition[1]) == condition[2]:
                steps.append(action_step)
    return steps


def justfile_recipes() -> dict[str, Any]:
    """Return the Justfile's recipes as `just --dump --dump-format json` reports them."""
    just = shutil.which("just")
    if just is None:
        pytest.skip("just is not installed; CI installs it, and locally see CONTRIBUTING.md")
    dump = subprocess.run(
        [just, "--dump", "--dump-format", "json"],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if dump.returncode != 0:
        # just refuses to load a Justfile whose recipe depends on a missing recipe.
        pytest.fail(f"just cannot load the Justfile:\n{dump.stderr}")
    return cast(dict[str, Any], json.loads(dump.stdout)["recipes"])
