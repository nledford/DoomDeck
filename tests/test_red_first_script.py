import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_red_first.py"
_spec = importlib.util.spec_from_file_location("check_red_first", SCRIPT)
assert _spec and _spec.loader
red_first = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = red_first
_spec.loader.exec_module(red_first)


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("test: reproduce the trailing space bug", "test"),
        ("test(proton): cover colon directories", "test"),
        ("test!: drop the legacy fixture", "test"),
        ("fix: keep trailing spaces", "fix"),
        ("feat(cli)!: rename install flags", "feat"),
        ("tests: plural is not a type", "tests"),
        ("Merge branch 'master' into fix/x", None),
        ("test:missing space after colon", None),
        ("test : space before colon", None),
        ("Test: capitalized", None),
        ("", None),
    ],
)
def test_commit_type_reads_the_conventional_commit_type(subject, expected):
    assert red_first.commit_type(subject) == expected


def test_select_test_paths_keeps_added_modified_and_renamed_test_modules():
    name_status = [
        "A\ttests/test_new_behavior.py",
        "M\ttests/test_cli_behavior.py",
        "R087\ttests/test_old_name.py\ttests/test_new_name.py",
        "C100\ttests/test_cli_behavior.py\ttests/test_copied_behavior.py",
        "M\ttests/bdd/test_doomdeck_features.py",
    ]

    assert red_first.select_test_paths(name_status) == [
        "tests/bdd/test_doomdeck_features.py",
        "tests/test_cli_behavior.py",
        "tests/test_copied_behavior.py",
        "tests/test_new_behavior.py",
        "tests/test_new_name.py",
    ]


def test_select_test_paths_skips_deletions_helpers_and_non_test_files():
    name_status = [
        "D\ttests/test_removed.py",
        "M\ttests/conftest.py",
        "A\ttests/fixtures/sample.wad",
        "M\tsrc/doomdeck/domain/wads.py",
        "M\tscripts/test_tool.py",
        "A\ttests/test_notes.txt",
        "",
    ]

    assert red_first.select_test_paths(name_status) == []


def test_select_test_paths_runs_bdd_tests_when_a_feature_file_changes():
    name_status = ["M\tfeatures/install_moddb_wads.feature", "A\tfeatures/new_flow.feature"]

    assert red_first.select_test_paths(name_status) == ["tests/bdd"]


def _junit(failures, errors):
    return (
        '<?xml version="1.0" encoding="utf-8"?><testsuites>'
        f'<testsuite name="pytest" errors="{errors}" failures="{failures}" skipped="0" tests="3"></testsuite>'
        "</testsuites>"
    )


def test_red_problem_accepts_only_failing_tests_that_ran():
    assert red_first.red_problem(1, _junit(failures=1, errors=0)) is None
    assert "pass" in red_first.red_problem(0, _junit(failures=0, errors=0))
    assert "import" in red_first.red_problem(2, _junit(failures=0, errors=1))
    assert "no tests" in red_first.red_problem(5, _junit(failures=0, errors=0))
    assert red_first.red_problem(3, "") is not None
    assert red_first.red_problem(4, "") is not None


@pytest.mark.parametrize(("failures", "errors"), [(0, 1), (2, 1)])
def test_red_problem_rejects_tests_that_error_in_setup_or_teardown(failures, errors):
    problem = red_first.red_problem(1, _junit(failures=failures, errors=errors))

    assert problem is not None
    assert "setup or teardown" in problem


def test_unknown_base_ref_reports_git_error_without_traceback(tmp_path, monkeypatch, capsys):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x"],
        cwd=tmp_path,
        check=True,
    )
    monkeypatch.chdir(tmp_path)

    code = red_first.main(["no-such-base-ref"])

    assert code == 2
    assert "no-such-base-ref" in capsys.readouterr().err
