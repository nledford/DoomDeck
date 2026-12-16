"""CI runs the same `just` recipes contributors run, and the required aggregate covers every check."""
from __future__ import annotations

import fnmatch
import re
import shlex
from typing import Any

import pytest
import yaml
from project_files import (
    PROJECT_ROOT,
    justfile_recipes,
    local_action,
    local_action_names,
    pyproject,
    workflow,
    workflow_names,
)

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
LOCAL_ACTION_PREFIX = "./.github/actions/"


def local_action_name(step: dict[str, Any]) -> str | None:
    uses = step.get("uses", "")
    return uses.removeprefix(LOCAL_ACTION_PREFIX) if uses.startswith(LOCAL_ACTION_PREFIX) else None


def job_steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a job's steps with each local composite action replaced by the steps it runs."""
    steps: list[dict[str, Any]] = []
    for step in job.get("steps", []):
        action = local_action_name(step)
        steps.extend(job_steps(local_action(action)["runs"]) if action else [step])
    return steps


def run_steps() -> list[tuple[str, str, str]]:
    return [
        (name, job_id, step["run"])
        for name in CHECK_WORKFLOWS
        for job_id, job in workflow(name)["jobs"].items()
        for step in job_steps(job)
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
        for step in job_steps(job)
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


def test_every_job_checks_out_the_repository_before_it_uses_a_local_action() -> None:
    # GitHub reads a local action from the checked-out workspace, so a job without a checkout cannot find it.
    missing_checkout = []
    for name in workflow_names():
        for job_id, job in workflow(name)["jobs"].items():
            steps = job.get("steps", [])
            first_local = next((index for index, step in enumerate(steps) if local_action_name(step)), None)
            checked_out = any(step.get("uses", "").startswith("actions/checkout@") for step in steps[:first_local])
            if first_local is not None and not checked_out:
                missing_checkout.append(f"{name}:{job_id}")

    assert missing_checkout == []


@pytest.mark.parametrize("name", local_action_names())
def test_every_local_action_is_a_composite_whose_commands_name_a_shell(name: str) -> None:
    runs = local_action(name)["runs"]

    assert runs["using"] == "composite"
    # A composite action's `run` step has no default shell; GitHub rejects the action without one.
    assert [step["name"] for step in runs["steps"] if "run" in step and "shell" not in step] == []


def test_pull_request_mutation_runs_whenever_the_mutation_source_tree_changes() -> None:
    # `just mutation-diff` selects the in-scope modules itself, so the filter names whole trees,
    # and a module added to [tool.mutmut] only_mutate needs no workflow change.
    paths = workflow("mutation-pr.yml")["on"]["pull_request"]["paths"]
    sources = pyproject()["tool"]["mutmut"]["source_paths"]

    assert [source for source in sources if f"{source.rstrip('/')}/**" not in paths] == []
    assert {"tests/**", "pyproject.toml"} <= set(paths)


def test_diff_coverage_reports_on_the_coverage_one_pull_request_test_leg_uploads() -> None:
    test_job = workflow("checks.yml")["jobs"]["test"]
    upload = next(step for step in test_job["steps"] if step.get("uses", "").startswith("actions/upload-artifact@"))
    pull_request = workflow("pull-request.yml")["jobs"]
    report_job = pull_request["diff-coverage"]
    download = next(step for step in report_job["steps"] if step.get("uses", "").startswith("actions/download-artifact@"))
    report_script = next(step["run"] for step in report_job["steps"] if "run" in step and "diff-coverage" in step["run"])
    release_checks = next(job for job in workflow("release.yml")["jobs"].values() if "uses" in job)

    # One matrix leg measures coverage, and only when the pull request asks for it: release runs pay nothing.
    assert [entry.get("coverage") for entry in test_job["strategy"]["matrix"]["include"]] == ["true"]
    assert pull_request["checks"]["with"]["coverage"] == "true"
    assert "coverage" not in release_checks.get("with", {})
    # The report job waits for the upload, downloads the same artifact, and reads the uploaded file.
    assert report_job["needs"] in ("checks", ["checks"])
    assert download["with"]["name"] == upload["with"]["name"]
    assert ["diff-coverage-report", "origin/$BASE_REF", upload["with"]["path"]] in just_invocations(report_script)


def test_dependabot_updates_the_actions_every_local_action_pins() -> None:
    with (PROJECT_ROOT / ".github" / "dependabot.yml").open(encoding="utf-8") as file:
        updates = yaml.safe_load(file)["updates"]
    actions_update = next(update for update in updates if update["package-ecosystem"] == "github-actions")
    directories = actions_update.get("directories", [actions_update.get("directory")])

    # Dependabot's "/" reads only .github/workflows and a root action.yml.
    assert [
        name
        for name in local_action_names()
        if not any(fnmatch.fnmatchcase(f"/.github/actions/{name}", directory) for directory in directories)
    ] == []
