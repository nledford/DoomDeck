"""CI runs the same `just` recipes contributors run, and the required aggregate covers every check."""
from __future__ import annotations

import re
import shlex
from typing import Any

import pytest
from project_files import justfile_recipes, pyproject, workflow, workflow_names

# release.yml is the release itself and runs semantic-release directly; every other workflow is a check.
CHECK_WORKFLOWS = [name for name in workflow_names() if name != "release.yml"]
# Commands that prepare the job or report a result and run no check. Every other command must be `just`.
SETUP_AND_REPORT_COMMANDS = (
    ("uv", "sync"),
    ("git", "switch"),
    ("echo",),
    ("cat",),
    ("grep",),
    ("true",),
    ("exit",),
)
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SHELL_OPERATOR_CHARS = set("();<>|&")


def run_steps() -> list[tuple[str, str, str]]:
    return [
        (name, job_id, step["run"])
        for name in CHECK_WORKFLOWS
        for job_id, job in workflow(name)["jobs"].items()
        for step in job.get("steps", [])
        if "run" in step
    ]


def step_id(step: tuple[str, str, str]) -> str:
    name, job_id, script = step
    return f"{name}:{job_id}:{script.splitlines()[0]}"


def shell_commands(script: str) -> list[list[str]]:
    """Split a script into simple commands: words between `;`, `&&`, `||`, `|`, `&`, and parentheses.

    Redirections and their targets, `{ }` grouping, and leading variable assignments are dropped,
    so each command starts with the program it runs. A command made only of assignments is dropped.
    """
    commands: list[list[str]] = []
    for line in script.splitlines():
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
        words: list[str] = []
        index = 0
        while index < len(tokens):
            token = tokens[index]
            if set(token) <= SHELL_OPERATOR_CHARS and ("<" in token or ">" in token):
                if words and words[-1].isdigit():
                    words.pop()  # the file descriptor in `2>&1`
                index += 1  # skip the redirection target
            elif set(token) <= SHELL_OPERATOR_CHARS:
                commands.append(words)
                words = []
            elif token not in ("{", "}"):
                words.append(token)
            index += 1
        commands.append(words)
    for words in commands:
        while words and ASSIGNMENT.match(words[0]):
            words.pop(0)
    return [words for words in commands if words]


def is_setup_or_report(command: list[str]) -> bool:
    return any(tuple(command[: len(prefix)]) == prefix for prefix in SETUP_AND_REPORT_COMMANDS)


def just_invocations(script: str) -> list[list[str]]:
    """Return the operands of each `just` command in a script."""
    return [command[1:] for command in shell_commands(script) if command[0] == "just"]


def invoked_recipes(operands: list[str], recipes: dict[str, Any]) -> list[str]:
    """Split `just` operands into recipe names the way just does: each recipe takes up to its parameter count."""
    names: list[str] = []
    remaining_parameters = 0
    for operand in operands:
        if remaining_parameters and operand not in recipes:
            remaining_parameters -= 1
            continue
        names.append(operand)
        remaining_parameters = len(recipes[operand]["parameters"]) if operand in recipes else 0
    return names


@pytest.mark.parametrize("step", run_steps(), ids=step_id)
def test_every_command_in_a_check_workflow_is_a_just_recipe_or_setup(step: tuple[str, str, str]) -> None:
    name, job_id, script = step
    outside_just = [
        shlex.join(command)
        for command in shell_commands(script)
        if not (command[0] == "just" and len(command) > 1) and not is_setup_or_report(command)
    ]

    assert outside_just == [], (
        f"{name} job {job_id!r} runs commands outside `just`; put them in a Justfile recipe "
        "so CI and contributors run the same command"
    )


def test_every_recipe_a_check_workflow_runs_exists() -> None:
    recipes = justfile_recipes()
    missing = [
        f"{name}:{job_id}: just {recipe}"
        for name, job_id, script in run_steps()
        for operands in just_invocations(script)
        for recipe in invoked_recipes(operands, recipes)
        if recipe not in recipes
    ]

    assert missing == []


def test_every_dependency_of_the_check_recipe_exists() -> None:
    recipes = justfile_recipes()
    dependencies = [dependency["recipe"] for dependency in recipes["check"]["dependencies"]]

    assert dependencies, "`just check` should run the standard checks"
    assert [recipe for recipe in dependencies if recipe not in recipes] == []


def test_ci_runs_every_recipe_in_just_check() -> None:
    recipes = justfile_recipes()
    checks = workflow("checks.yml")
    run_in_ci = {
        recipe
        for job in checks["jobs"].values()
        for step in job.get("steps", [])
        if "run" in step
        for operands in just_invocations(step["run"])
        for recipe in invoked_recipes(operands, recipes)
    }
    dependencies = [dependency["recipe"] for dependency in recipes["check"]["dependencies"]]

    assert [recipe for recipe in dependencies if recipe not in run_in_ci] == [], (
        "checks.yml must run every recipe `just check` runs, or CI passes changes `just check` rejects"
    )


def test_ci_passed_needs_every_other_job_in_the_checks_workflow() -> None:
    jobs = workflow("checks.yml")["jobs"]
    aggregate = jobs["ci-passed"]

    assert sorted(aggregate["needs"]) == sorted(job_id for job_id in jobs if job_id != "ci-passed")


def test_ci_passed_fails_unless_every_needed_job_succeeds() -> None:
    aggregate = workflow("checks.yml")["jobs"]["ci-passed"]
    gate_conditions = " ".join(step.get("if", "") for step in aggregate["steps"])

    # Branch protection requires this check by name.
    assert aggregate["name"] == "CI passed"
    # Without always() the aggregate is skipped when a needed job fails, and GitHub counts a skipped check as passing.
    assert aggregate["if"] == "always()"
    for result in ("failure", "cancelled", "skipped"):
        assert f"contains(needs.*.result, '{result}')" in gate_conditions


def test_ci_tests_every_python_version_the_package_declares() -> None:
    test_job = workflow("checks.yml")["jobs"]["test"]
    prefix = "Programming Language :: Python :: 3."
    declared = [
        classifier.removeprefix("Programming Language :: Python :: ")
        for classifier in pyproject()["project"]["classifiers"]
        if classifier.startswith(prefix)
    ]

    assert sorted(test_job["strategy"]["matrix"]["python-version"]) == sorted(declared)
    assert test_job["env"]["UV_PYTHON"] == "${{ matrix.python-version }}", "each matrix entry must select its Python"
