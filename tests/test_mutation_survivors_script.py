import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_mutation_survivors.py"
_spec = importlib.util.spec_from_file_location("check_mutation_survivors", SCRIPT)
assert _spec and _spec.loader
survivors = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = survivors
_spec.loader.exec_module(survivors)

RESULTS = """\
    doomdeck.domain.wads.x_clean_pwad_filename__mutmut_31: survived
    doomdeck.domain.wads.x_clean_pwad_filename__mutmut_40: killed
    doomdeck.domain.wads.x_other__mutmut_2: no tests
    doomdeck.domain.presets.x_load__mutmut_7: timeout
    doomdeck.domain.presets.x_load__mutmut_8: suspicious
    doomdeck.domain.presets.x_load__mutmut_9: not checked
"""


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_check_passes_when_every_survivor_is_a_listed_equivalent(tmp_path, capsys):
    results = _write(tmp_path, "results.txt", "    doomdeck.domain.wads.x_f__mutmut_1: survived\n")
    equivalents = _write(tmp_path, "eq.txt", "# split(None) equals split(' ') here\ndoomdeck.domain.wads.x_f__mutmut_1\n")

    code = survivors.main(["check", "--results", str(results), "--equivalents", str(equivalents)])

    assert code == 0
    assert "except the listed equivalents" in capsys.readouterr().out


def test_check_fails_listing_unlisted_survivors_of_every_failing_status(tmp_path, capsys):
    results = _write(tmp_path, "results.txt", RESULTS)
    equivalents = _write(
        tmp_path, "eq.txt", "doomdeck.domain.wads.x_clean_pwad_filename__mutmut_31  # equivalent\n"
    )

    code = survivors.main(["check", "--results", str(results), "--equivalents", str(equivalents)])

    out = capsys.readouterr().out
    assert code == 1
    assert "doomdeck.domain.wads.x_other__mutmut_2: no tests" in out
    assert "doomdeck.domain.presets.x_load__mutmut_8: suspicious" in out
    assert "x_load__mutmut_7: timeout" not in out
    assert "x_clean_pwad_filename__mutmut_31" not in out
    assert "mutmut_40" not in out
    assert "mutmut_9" not in out


def test_check_counts_timed_out_mutants_as_detected_and_reports_how_many(tmp_path, capsys):
    results = _write(
        tmp_path,
        "results.txt",
        "    doomdeck.domain.presets.x_load__mutmut_7: timeout\n"
        "    doomdeck.domain.presets.x_load__mutmut_8: timeout\n"
        "    doomdeck.domain.presets.x_load__mutmut_9: killed\n",
    )
    equivalents = _write(tmp_path, "eq.txt", "")

    code = survivors.main(["check", "--results", str(results), "--equivalents", str(equivalents)])

    out = capsys.readouterr().out
    assert code == 0
    assert "x_load__mutmut_7" not in out
    assert "2 mutants timed out" in out


def test_check_reports_a_listed_equivalent_that_now_times_out_as_stale(tmp_path, capsys):
    results = _write(tmp_path, "results.txt", "    doomdeck.domain.wads.x_f__mutmut_1: timeout\n")
    equivalents = _write(tmp_path, "eq.txt", "doomdeck.domain.wads.x_f__mutmut_1\n")

    code = survivors.main(["check", "--results", str(results), "--equivalents", str(equivalents)])

    out = capsys.readouterr().out
    assert code == 1
    assert "Stale entries" in out


def test_check_reports_equivalents_that_no_longer_survive_as_stale(tmp_path, capsys):
    results = _write(tmp_path, "results.txt", "    doomdeck.domain.wads.x_f__mutmut_1: killed\n")
    equivalents = _write(tmp_path, "eq.txt", "doomdeck.domain.wads.x_f__mutmut_1\n")

    code = survivors.main(["check", "--results", str(results), "--equivalents", str(equivalents)])

    out = capsys.readouterr().out
    assert code == 1
    assert "Stale entries" in out
    assert "doomdeck.domain.wads.x_f__mutmut_1" in out


def test_check_limited_to_modules_ignores_other_survivors_and_equivalents(tmp_path, capsys):
    results = _write(tmp_path, "results.txt", RESULTS)
    equivalents = _write(tmp_path, "eq.txt", "doomdeck.domain.wads.x_clean_pwad_filename__mutmut_31\n")

    code = survivors.main(
        ["check", "--results", str(results), "--equivalents", str(equivalents), "--module", "doomdeck.domain.presets"]
    )

    out = capsys.readouterr().out
    assert code == 1
    assert "x_load__mutmut_8: suspicious" in out
    assert "doomdeck.domain.wads" not in out


def test_check_limited_to_a_package_excludes_its_submodules(tmp_path, capsys):
    results = _write(
        tmp_path,
        "results.txt",
        "    doomdeck.domain.x_top__mutmut_1: survived\n    doomdeck.domain.wads.x_f__mutmut_1: survived\n",
    )
    equivalents = _write(tmp_path, "eq.txt", "")

    code = survivors.main(
        ["check", "--results", str(results), "--equivalents", str(equivalents), "--module", "doomdeck.domain"]
    )

    out = capsys.readouterr().out
    assert code == 1
    assert "doomdeck.domain.x_top__mutmut_1" in out
    assert "doomdeck.domain.wads" not in out


def test_changed_modules_keeps_only_python_files_inside_the_mutation_scope():
    paths = [
        "src/doomdeck/domain/wads.py",
        "src/doomdeck/domain/__init__.py",
        "src/doomdeck/cli.py",
        "src/doomdeck/domain/notes.txt",
        "tests/test_wads.py",
    ]

    modules = survivors.changed_modules(paths, ["src/doomdeck/domain/*"], "src/")

    assert modules == ["doomdeck.domain", "doomdeck.domain.wads"]
