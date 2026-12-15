"""Check that a behavior change starts with a red `test:` commit.

Takes the first non-merge commit on HEAD that BASE does not contain and requires it to be
a Conventional Commit of type `test`. The test modules that commit adds or changes (all of
`tests/bdd` when it changes a `features/*.feature` file) must fail at run time against the
`src/` the commit was written on (its parent's), and must pass at HEAD.

Both runs use the current interpreter, with `src/` of the tree under test first on
`PYTHONPATH`, so dependency changes between the two commits are not isolated.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

COMMIT_TYPE = re.compile(r"^(?P<type>[a-z]+)(?:\([^()]*\))?!?: \S")
TEST_MODULE_PATTERNS = ("test_*.py", "*_test.py")
BDD_TESTS = "tests/bdd"
PYTEST_TESTS_FAILED = 1


def commit_type(subject: str) -> str | None:
    """Return the Conventional Commit type of `subject`, or None when it has none."""
    match = COMMIT_TYPE.match(subject)
    return match.group("type") if match else None


def _is_test_module(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return (
        len(parts) > 1
        and parts[0] == "tests"
        and any(fnmatch.fnmatch(parts[-1], pattern) for pattern in TEST_MODULE_PATTERNS)
    )


def select_test_paths(name_status: Iterable[str]) -> list[str]:
    """Pick the pytest targets from `git diff-tree --name-status` lines of one commit."""
    targets: set[str] = set()
    for line in name_status:
        fields = line.split("\t")
        if len(fields) < 2 or fields[0].startswith("D"):
            continue
        path = fields[-1]
        if _is_test_module(path):
            targets.add(path)
        elif path.startswith("features/") and path.endswith(".feature"):
            targets.add(BDD_TESTS)
    return sorted(targets)


def _junit_counts(junit_xml: str) -> tuple[int, int]:
    """Sum the `failures` and `errors` attributes of every testsuite in a JUnit report."""
    root = ElementTree.fromstring(junit_xml)
    suites = [root] if root.tag == "testsuite" else root.iter("testsuite")
    failures = errors = 0
    for suite in suites:
        failures += int(suite.get("failures", "0"))
        errors += int(suite.get("errors", "0"))
    return failures, errors


def red_problem(returncode: int, junit_xml: str) -> str | None:
    """Explain why a pytest run at the base is not a run-time failure, or None if it is.

    Exit code 1 also covers setup and teardown errors, so the JUnit report must show
    failures and no errors.
    """
    if returncode == PYTEST_TESTS_FAILED:
        failures, errors = _junit_counts(junit_xml)
        if errors:
            return f"{errors} test(s) error during setup or teardown; tests must fail in their own body"
        if not failures:
            return "pytest exited 1 but reported no failing tests"
        return None
    if returncode == 0:
        return "the tests pass against the base src/, so they do not require the change"
    if returncode == 2:
        return "pytest stopped before running the tests (import or collection error); tests must fail at run time"
    if returncode == 5:
        return "pytest collected no tests"
    return f"pytest exited with code {returncode} (internal or usage error)"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def _extract(tree_ish: str, destination: Path, *paths: str) -> None:
    archive = subprocess.Popen(["git", "archive", "--format=tar", tree_ish, *paths], stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", str(destination)], stdin=archive.stdout, check=True)
    assert archive.stdout is not None
    archive.stdout.close()
    if archive.wait() != 0:
        raise subprocess.CalledProcessError(archive.returncode, archive.args)


def _pytest(root: Path, targets: list[str], *extra_args: str) -> int:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(root / "src"), env.get("PYTHONPATH")]))
    print(f"$ pytest {' '.join(targets)}  (in {root})", flush=True)
    command = [sys.executable, "-m", "pytest", "-q", *extra_args, *targets]
    return subprocess.run(command, check=False, cwd=root, env=env).returncode


def _run_at_base(commit: str, targets: list[str]) -> str | None:
    """Run `targets` from `commit` against the `src/` of its parent, in a scratch tree."""
    with tempfile.TemporaryDirectory(prefix="doomdeck-red-first-") as scratch:
        scratch_path = Path(scratch)
        root = scratch_path / "tree"
        root.mkdir()
        _extract(commit, root)
        shutil.rmtree(root / "src", ignore_errors=True)
        _extract(f"{commit}^", root, "src")
        junit = scratch_path / "red.xml"
        returncode = _pytest(root, targets, f"--junitxml={junit}")
        return red_problem(returncode, junit.read_text(encoding="utf-8") if junit.is_file() else "")


def check(base: str) -> list[str]:
    """Return the red-first violations of HEAD against `base`; empty means it passes."""
    commits = _git("rev-list", "--reverse", "--topo-order", "--no-merges", f"{base}..HEAD").split()
    if not commits:
        return [f"No commits on HEAD after {base}."]
    first = commits[0]
    subject = _git("log", "-1", "--format=%s", first).strip()
    print(f"First commit after {base}: {first[:12]} {subject}")
    if commit_type(subject) != "test":
        return [f"The first commit after {base} must be a `test:` commit, not: {subject}"]

    targets = select_test_paths(_git("diff-tree", "--no-commit-id", "-r", "-M", "--name-status", first).splitlines())
    if not targets:
        return [f"{first[:12]} adds or changes no test modules under tests/ and no features/*.feature files."]
    print("Test targets:", *targets)

    problems: list[str] = []
    print("\nRunning at the base (expected to fail):", flush=True)
    base_problem = _run_at_base(first, targets)
    if base_problem:
        problems.append(f"At the base: {base_problem}.")

    top = Path(_git("rev-parse", "--show-toplevel").strip())
    head_targets = [target for target in targets if (top / target).exists()]
    if not head_targets:
        return [*problems, "None of the test targets exist at HEAD."]
    print("\nRunning at HEAD (expected to pass):", flush=True)
    if _pytest(top, head_targets) != 0:
        problems.append("At HEAD: the tests do not pass.")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base", nargs="?", default="origin/master", help="git ref the branch targets")
    args = parser.parse_args(argv)

    try:
        problems = check(args.base)
    except subprocess.CalledProcessError as error:
        print((error.stderr or str(error)).rstrip(), file=sys.stderr)
        return 2
    if problems:
        print("\nRed-first check failed:")
        print("\n".join(f"  {problem}" for problem in problems))
        return 1
    print("\nRed-first check passed: the first commit adds tests that fail at the base and pass at HEAD.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
