from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from typing import Any, cast

import yaml

import doomdeck

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEMVER_PATTERN = re.compile(
    r"^(0|[1-9]\d*)\."
    r"(0|[1-9]\d*)\."
    r"(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


def pyproject_data() -> dict[str, Any]:
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as pyproject:
        return tomllib.load(pyproject)


def project_metadata() -> dict[str, Any]:
    return cast(dict[str, Any], pyproject_data()["project"])


def release_workflow() -> dict[str, Any]:
    workflow_path = PROJECT_ROOT / ".github" / "workflows" / "release.yml"
    return cast(dict[str, Any], yaml.load(workflow_path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader))


class VersioningBehaviorTests(unittest.TestCase):
    def test_project_version_uses_semantic_versioning(self) -> None:
        version = project_metadata()["version"]

        self.assertIsInstance(version, str)
        self.assertRegex(version, SEMVER_PATTERN)

    def test_package_version_matches_project_metadata(self) -> None:
        self.assertEqual(doomdeck.__version__, project_metadata()["version"])

    def test_release_notes_describe_the_conventional_commit_bump_policy(self) -> None:
        contributing = (PROJECT_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

        self.assertIn("Conventional Commits", contributing)
        self.assertIn("fix:", contributing)
        self.assertIn("feat:", contributing)
        self.assertIn("BREAKING CHANGE", contributing)
        self.assertIn("just release-check", contributing)

    def test_semantic_release_is_configured_for_local_version_checks(self) -> None:
        pyproject = pyproject_data()
        dev_dependencies = pyproject["dependency-groups"]["dev"]
        semantic_release = pyproject["tool"]["semantic_release"]

        self.assertTrue(
            any(dependency.startswith("python-semantic-release") for dependency in dev_dependencies)
        )
        self.assertTrue(any(dependency.startswith("ruff") for dependency in dev_dependencies))
        self.assertTrue(any(dependency.startswith("ty") for dependency in dev_dependencies))
        self.assertEqual(semantic_release["assets"], ["uv.lock", "requirements-runtime.lock"])
        self.assertTrue(semantic_release["allow_zero_version"])
        self.assertIn("uv export --frozen --no-dev --no-emit-project", semantic_release["build_command"])
        self.assertTrue(semantic_release["build_command"].endswith("uv build --clear"))
        self.assertIn("[skip ci]", semantic_release["commit_message"])
        self.assertEqual(semantic_release["commit_parser"], "conventional")
        self.assertEqual(semantic_release["tag_format"], "v{version}")
        self.assertEqual(semantic_release["version_toml"], ["pyproject.toml:project.version"])
        self.assertEqual(
            semantic_release["version_variables"],
            ["src/doomdeck/__init__.py:__version__"],
        )
        self.assertEqual(
            semantic_release["changelog"]["insertion_flag"],
            "<!-- version list -->",
        )
        self.assertEqual(
            semantic_release["changelog"]["default_templates"]["changelog_file"],
            "CHANGELOG.md",
        )
        justfile = (PROJECT_ROOT / "Justfile").read_text(encoding="utf-8")
        self.assertIn("git merge-base --is-ancestor", justfile)
        self.assertIn("version --patch --print", justfile)
        self.assertIn("import doomdeck", justfile)
        self.assertNotIn("import tomllib", justfile)
        self.assertTrue(semantic_release["remote"]["ignore_token_for_push"])
        self.assertTrue(semantic_release["publish"]["upload_to_vcs_release"])

    def test_justfile_exposes_noop_release_commands(self) -> None:
        justfile = (PROJECT_ROOT / "Justfile").read_text(encoding="utf-8")

        self.assertIn('[group("release")]', justfile)
        self.assertIn("release-check:", justfile)
        self.assertIn("semantic-release --noop version --print --no-push --no-vcs-release", justfile)
        self.assertIn("release-dry-run:", justfile)
        self.assertIn("semantic-release --noop version --no-push --no-vcs-release", justfile)

    def test_project_checks_run_lint_and_typecheck(self) -> None:
        pyproject = pyproject_data()
        justfile = (PROJECT_ROOT / "Justfile").read_text(encoding="utf-8")

        self.assertEqual(pyproject["tool"]["ruff"]["lint"]["extend-select"], ["C901"])
        self.assertEqual(pyproject["tool"]["ruff"]["lint"]["mccabe"]["max-complexity"], 15)
        self.assertIn("ruff-check:", justfile)
        self.assertIn("{{ uv }} run ruff check .", justfile)
        self.assertIn("ty-check:", justfile)
        self.assertIn("{{ uv }} run ty check", justfile)
        self.assertIn("maintainability-baseline.txt", justfile)
        self.assertIn("radon mi src tests -n C", justfile)
        self.assertNotIn("radon mi src tests -s -n D", justfile)
        self.assertIn(
            "check: just-check installer-check installer-lint runtime-lock-check pycompile ruff-check ty-check "
            "architecture-check test",
            justfile,
        )
        self.assertIn("{{ uv }} run lint-imports", justfile)
        self.assertIn("importlinter", pyproject["tool"])

    def test_changelog_is_ready_for_semantic_release_updates(self) -> None:
        changelog = (PROJECT_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

        self.assertIn("# Changelog", changelog)
        self.assertIn("<!-- version list -->", changelog)
        self.assertIn("## v1.0.0", changelog)
        self.assertIn("## v0.2.0", changelog)
        self.assertIn("## v0.1.0", changelog)

    def test_release_docs_describe_detached_tag_recovery(self) -> None:
        contributing = (PROJECT_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

        self.assertIn("detached release tags", contributing)

    def test_justfile_uses_uv_from_path_by_default(self) -> None:
        justfile = (PROJECT_ROOT / "Justfile").read_text(encoding="utf-8")

        self.assertIn('uv := env_var_or_default("UV", "uv")', justfile)
        self.assertNotIn("/home/deck/.local/bin/uv", justfile)

    def test_github_release_workflow_runs_tests_before_publishing_release_assets(self) -> None:
        workflow = (PROJECT_ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        workflow_data = release_workflow()

        self.assertEqual(workflow_data["name"], "Release")
        self.assertIn("test", workflow_data["jobs"])
        self.assertIn("release", workflow_data["jobs"])
        self.assertIn("push:", workflow)
        self.assertIn('branches: ["master"]', workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("contents: write", workflow)
        self.assertEqual(workflow_data["jobs"]["test"]["uses"], "./.github/workflows/checks.yml")
        self.assertEqual(workflow_data["jobs"]["test"]["with"]["fetch-depth"], "0")
        self.assertEqual(workflow_data["jobs"]["release"]["needs"], "test")
        self.assertEqual(workflow_data["jobs"]["release"]["environment"], "release")
        release_checkout = workflow_data["jobs"]["release"]["steps"][0]["with"]
        self.assertEqual(release_checkout["ssh-key"], "${{ secrets.RELEASE_DEPLOY_KEY }}")
        self.assertNotIn("persist-credentials", release_checkout)
        self.assertIn("uv run semantic-release version", workflow)
        self.assertIn("git merge-base --is-ancestor", workflow)
        self.assertIn("semantic-release version --patch --print", workflow)
        self.assertIn("force_patch", workflow)
        self.assertIn("uv run semantic-release publish", workflow)
        self.assertIn("GH_TOKEN: ${{ github.token }}", workflow)
        self.assertIn("GIT_COMMIT_AUTHOR: github-actions[bot]", workflow)
        self.assertNotIn("pypi", workflow.lower())

    def test_reusable_checks_workflow_runs_just_recipes_on_every_supported_python(self) -> None:
        checks_path = PROJECT_ROOT / ".github" / "workflows" / "checks.yml"
        workflow = checks_path.read_text(encoding="utf-8")
        checks = cast(dict[str, Any], yaml.load(workflow, Loader=yaml.BaseLoader))
        test_job = checks["jobs"]["test"]
        static_runs = [step.get("run", "") for step in checks["jobs"]["static"]["steps"]]
        test_runs = [step.get("run", "") for step in test_job["steps"]]

        self.assertIn("workflow_call", checks["on"])
        self.assertEqual(
            test_job["strategy"]["matrix"]["python-version"],
            ["3.10", "3.11", "3.12", "3.13", "3.14"],
        )
        self.assertEqual(test_job["env"]["UV_PYTHON"], "${{ matrix.python-version }}")
        for recipe in (
            "just just-check",
            "just runtime-lock-check",
            "just pycompile",
            "just ruff-check",
            "just ty-check",
            "just architecture-check",
            "just installer-check",
            "just installer-lint",
            "just actionlint",
        ):
            self.assertIn(recipe, static_runs)
        self.assertIn("just test", test_runs)
        self.assertIn("just cli-help module-help legacy-help", test_runs)
        self.assertIn("just build", test_runs)
        justfile = (PROJECT_ROOT / "Justfile").read_text(encoding="utf-8")
        self.assertIn("{{ uv }} export --frozen --no-dev --no-emit-project", justfile)
        self.assertIn("diff -u requirements-runtime.lock", justfile)
        self.assertIn("{{ uv }} run pytest", justfile)
        self.assertIn("{{ uv }} build --clear", justfile)
        self.assertEqual(checks["jobs"]["ci-passed"]["name"], "CI passed")
        self.assertEqual(checks["jobs"]["ci-passed"]["needs"], ["static", "test", "release-check"])

    def test_pull_request_workflow_reports_diff_coverage_outside_required_checks(self) -> None:
        workflow_path = PROJECT_ROOT / ".github" / "workflows" / "pull-request.yml"
        pull_request = cast(
            dict[str, Any], yaml.load(workflow_path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        )
        job = pull_request["jobs"]["diff-coverage"]
        runs = "\n".join(step.get("run", "") for step in job["steps"])

        self.assertEqual(job["steps"][0]["with"]["fetch-depth"], "0")
        self.assertIn('just diff-coverage "origin/$BASE_REF"', runs)
        self.assertIn('>> "$GITHUB_STEP_SUMMARY"', runs)
        self.assertNotIn("--fail-under", runs)
        self.assertNotIn("needs", job)

    def test_justfile_runs_the_red_first_check_against_a_base(self) -> None:
        justfile = (PROJECT_ROOT / "Justfile").read_text(encoding="utf-8")

        self.assertIn('red-first base="origin/master":', justfile)
        self.assertIn('{{ uv }} run python scripts/check_red_first.py "{{ base }}"', justfile)

    def test_red_first_workflow_runs_only_for_the_behavior_label(self) -> None:
        workflow_path = PROJECT_ROOT / ".github" / "workflows" / "red-first.yml"
        red_first = cast(
            dict[str, Any], yaml.load(workflow_path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        )
        job = red_first["jobs"]["red-first"]
        runs = "\n".join(step.get("run", "") for step in job["steps"])
        checkout = job["steps"][0]["with"]

        self.assertEqual(list(red_first["on"]), ["pull_request"])
        self.assertTrue({"labeled", "unlabeled", "synchronize"} <= set(red_first["on"]["pull_request"]["types"]))
        self.assertEqual(job["if"], "contains(github.event.pull_request.labels.*.name, 'behavior')")
        self.assertEqual(checkout["ref"], "${{ github.event.pull_request.head.sha }}")
        self.assertEqual(checkout["fetch-depth"], "0")
        self.assertIn('just red-first "origin/$BASE_REF"', runs)
        self.assertIn('>> "$GITHUB_STEP_SUMMARY"', runs)


if __name__ == "__main__":
    unittest.main()
