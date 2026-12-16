"""Rules the automated release depends on, read from release.yml and [tool.semantic_release]."""
from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
from project_files import (
    ACTIONS_DIR,
    PROJECT_ROOT,
    WORKFLOWS_DIR,
    job_steps,
    pyproject,
    workflow,
    workflow_names,
)

import doomdeck

SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


def semantic_release() -> dict[str, Any]:
    return pyproject()["tool"]["semantic_release"]


def release_job() -> dict[str, Any]:
    return workflow("release.yml")["jobs"]["release"]


def release_checkout() -> dict[str, Any]:
    return next(step for step in release_job()["steps"] if step.get("uses", "").startswith("actions/checkout@"))


def test_release_job_runs_only_after_the_reusable_checks_pass() -> None:
    jobs = workflow("release.yml")["jobs"]
    needs = release_job()["needs"]
    check_jobs = [name for name, job in jobs.items() if job.get("uses", "").endswith(".github/workflows/checks.yml")]

    assert check_jobs, "release.yml must run the reusable checks.yml workflow"
    assert set(check_jobs) <= set([needs] if isinstance(needs, str) else needs), (
        "the release job must need the checks.yml job, so a failing check blocks the release"
    )


def test_releases_start_only_from_master_and_never_from_the_release_bot() -> None:
    release = workflow("release.yml")

    assert release["on"]["push"]["branches"] == ["master"]
    assert "github.ref == 'refs/heads/master'" in release_job()["if"]
    # The release commit is pushed by the bot; a run started by it would release again.
    assert "github.actor != 'github-actions[bot]'" in release_job()["if"]


def test_release_commit_message_skips_ci() -> None:
    # Without [skip ci], pushing the release commit to master starts another release run.
    assert "[skip ci]" in semantic_release()["commit_message"]


def test_release_checkout_pushes_with_the_deploy_key_in_the_release_environment() -> None:
    checkout = release_checkout()["with"]

    assert release_job()["environment"] == "release", "the deploy key secret lives in the `release` environment"
    assert checkout["ssh-key"] == "${{ secrets.RELEASE_DEPLOY_KEY }}"
    assert checkout.get("persist-credentials", "true") != "false", "semantic-release pushes with the checkout's key"
    assert semantic_release()["remote"]["ignore_token_for_push"] is True
    assert checkout["fetch-depth"] == "0", "semantic-release needs every commit and tag since the last release"


def test_release_job_does_not_install_just() -> None:
    # The job holds a write token and the deploy key; setup-just would get the token and the job runs no recipe.
    uses = [step["uses"].split("@")[0] for step in job_steps(release_job()) if "uses" in step]

    assert "extractions/setup-just" not in uses
    assert "astral-sh/setup-uv" in uses, "the step expansion must still reach the shared setup action"


def test_only_the_release_job_can_write_to_the_repository() -> None:
    release = workflow("release.yml")
    writers = [
        name
        for name, job in release["jobs"].items()
        if "write" in job.get("permissions", {}).values()
    ]

    assert "write" not in release["permissions"].values()
    assert writers == ["release"]


def test_release_tags_are_v_followed_by_the_version() -> None:
    assert semantic_release()["tag_format"] == "v{version}"


def test_release_updates_the_project_version_and_both_lock_files() -> None:
    config = semantic_release()

    assert config["version_toml"] == ["pyproject.toml:project.version"]
    assert "src/doomdeck/__init__.py:__version__" in config["version_variables"]
    assert {"uv.lock", "requirements-runtime.lock"} <= set(config["assets"])
    assert "--output-file requirements-runtime.lock" in config["build_command"], (
        "the build must regenerate the runtime lock it commits as an asset"
    )


def test_versions_come_from_conventional_commits_including_squash_merges() -> None:
    config = semantic_release()

    assert config["commit_parser"] == "conventional"
    assert config["commit_parser_options"]["parse_squash_commits"] is True


def test_pull_request_title_types_match_the_commit_types_semantic_release_accepts() -> None:
    # Squash merges use the PR title as the commit subject, so the title lint is the commit lint.
    title_check = workflow("pr-title.yml")["jobs"]["lint-title"]["steps"][0]
    title_types = title_check["with"]["types"].split()

    assert sorted(title_types) == sorted(semantic_release()["commit_parser_options"]["allowed_tags"])


def test_nothing_publishes_to_pypi() -> None:
    # Workflows and the local composite actions they run.
    files = [WORKFLOWS_DIR / name for name in workflow_names()] + sorted(ACTIONS_DIR.glob("*/action.yml"))
    for path in files:
        text = path.read_text(encoding="utf-8").lower()
        name = path.relative_to(PROJECT_ROOT)
        for marker in ("pypi", "uv publish", "twine"):
            assert marker not in text, f"{name} mentions {marker!r}; DoomDeck is not published to PyPI"
    assert semantic_release()["publish"]["upload_to_vcs_release"] is True


def test_package_version_is_semver_and_matches_pyproject() -> None:
    version = pyproject()["project"]["version"]

    assert SEMVER.match(version), f"{version!r} is not a semantic version"
    assert doomdeck.__version__ == version


def test_changelog_keeps_the_marker_semantic_release_inserts_after() -> None:
    changelog = semantic_release()["changelog"]
    changelog_file = PROJECT_ROOT / changelog["default_templates"]["changelog_file"]

    assert changelog["insertion_flag"] in changelog_file.read_text(encoding="utf-8"), (
        f"{changelog_file.name} lost {changelog['insertion_flag']!r}; semantic-release cannot add entries without it"
    )


class ReleasePlan:
    """Runs release.yml's `release-plan` step in a scratch repository with a stand-in `uv`.

    The stand-in prints `next_version` for `semantic-release version --print` and
    `patch_version` when `--patch` is passed, as semantic-release would.
    """

    def __init__(self, tmp_path: Path) -> None:
        self.repo = tmp_path / "repo"
        self.bin = tmp_path / "bin"
        self.output = tmp_path / "github-output"
        self.repo.mkdir()
        self.bin.mkdir()
        self.env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GITHUB_OUTPUT": str(self.output),
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
        }
        self.git("init", "-q", "-b", "master")
        self.commit("initial")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True, text=True
        ).stdout.strip()

    def commit(self, message: str) -> str:
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def tag_off_branch(self, tag: str) -> None:
        """Tag a commit that master does not contain, like a release whose commit was lost."""
        master = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "--detach")
        self.commit(f"lost release {tag}")
        self.git("tag", tag)
        self.git("checkout", "-q", "master")
        assert self.git("rev-parse", "HEAD") == master

    def run(self, next_version: str, patch_version: str) -> subprocess.CompletedProcess[str]:
        uv = self.bin / "uv"
        uv.write_text(
            f'#!/bin/sh\ncase "$*" in *--patch*) echo {patch_version} ;; *) echo {next_version} ;; esac\n',
            encoding="utf-8",
        )
        uv.chmod(uv.stat().st_mode | stat.S_IEXEC)
        step = next(step for step in release_job()["steps"] if step.get("id") == "release-plan")
        script = self.repo.parent / "release-plan.sh"
        script.write_text(step["run"], encoding="utf-8")
        # The shell GitHub Actions uses for `run:` steps on Linux.
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
            check=False,
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def outputs(self) -> dict[str, str]:
        lines = self.output.read_text(encoding="utf-8").splitlines() if self.output.exists() else []
        return dict(line.split("=", 1) for line in lines)


def test_detached_release_tag_forces_the_next_patch_release(tmp_path: Path) -> None:
    plan = ReleasePlan(tmp_path)
    plan.tag_off_branch("v1.0.1")

    result = plan.run(next_version="1.0.1", patch_version="1.0.2")

    assert result.returncode == 0, result.stderr
    assert plan.outputs() == {"release_needed": "true", "version": "1.0.2", "tag": "v1.0.2", "force_patch": "true"}


def test_detached_release_tag_recovery_refuses_to_reuse_an_existing_recovery_tag(tmp_path: Path) -> None:
    plan = ReleasePlan(tmp_path)
    plan.tag_off_branch("v1.0.1")
    plan.tag_off_branch("v1.0.2")

    result = plan.run(next_version="1.0.1", patch_version="1.0.2")

    assert result.returncode == 1
    assert "Recovery tag v1.0.2 already exists" in result.stderr
    assert "release_needed" not in plan.outputs()


@pytest.mark.parametrize(
    ("tag_on_master", "expected"),
    [
        (False, {"release_needed": "true", "version": "1.0.1", "tag": "v1.0.1", "force_patch": "false"}),
        (True, {"release_needed": "false"}),
    ],
    ids=["new-version", "version-already-released-on-master"],
)
def test_release_plan_without_a_detached_tag(tmp_path: Path, tag_on_master: bool, expected: dict[str, str]) -> None:
    plan = ReleasePlan(tmp_path)
    if tag_on_master:
        plan.git("tag", "v1.0.1")

    result = plan.run(next_version="1.0.1", patch_version="1.0.2")

    assert result.returncode == 0, result.stderr
    assert plan.outputs() == expected
