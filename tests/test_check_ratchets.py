"""The strictest settings the checks have reached. Tighten them freely; loosening needs the maintainer."""
from __future__ import annotations

from typing import Any

from hypothesis import settings
from project_files import PROJECT_ROOT, pyproject

LOOSENING = (
    "Loosening a check needs the maintainer's approval (AGENTS.md, 'Checks and evidence'). "
    "If you tightened it instead, record the new value in tests/test_check_ratchets.py."
)

MAX_COMPLEXITY = 15
MUTATION_SCOPE = {"src/doomdeck/domain/*"}
# Each contract's minimum: its type and, per module list, the entries it must still contain.
IMPORT_CONTRACTS: dict[str, dict[str, Any]] = {
    "Layers depend inward: cli -> application -> infrastructure -> domain": {
        "type": "layers",
        "layers": ["doomdeck.cli", "doomdeck.application", "doomdeck.infrastructure", "doomdeck.domain"],
    },
    "Domain performs no process, network, or filesystem-mutation I/O": {
        "type": "forbidden",
        "source_modules": ["doomdeck.domain"],
        "forbidden_modules": ["http", "os", "shutil", "socket", "subprocess", "tarfile", "tempfile", "zipfile"],
    },
    "Only the CLI adapter parses command-line arguments": {
        "type": "forbidden",
        "source_modules": ["doomdeck.application", "doomdeck.domain", "doomdeck.infrastructure"],
        "forbidden_modules": ["argparse"],
    },
    "Application reaches Steam VDF files only through the SteamLibrary port": {
        "type": "forbidden",
        "source_modules": ["doomdeck.application"],
        "forbidden_modules": [
            "doomdeck.infrastructure.binary_vdf",
            "doomdeck.infrastructure.steam_compat",
            "doomdeck.infrastructure.steam_input_vdf",
            "doomdeck.infrastructure.steam_library",
            "doomdeck.infrastructure.steam_shortcuts",
        ],
    },
    "Application reaches GitHub, ModDB, and downloads only through source ports": {
        "type": "forbidden",
        "source_modules": ["doomdeck.application"],
        "forbidden_modules": [
            "doomdeck.infrastructure.downloads",
            "doomdeck.infrastructure.github_api",
            "doomdeck.infrastructure.github_releases",
            "doomdeck.infrastructure.moddb",
        ],
    },
}


def ruff_lint() -> dict[str, Any]:
    return pyproject()["tool"]["ruff"]["lint"]


def import_contracts() -> dict[str, dict[str, Any]]:
    return {contract["name"]: contract for contract in pyproject()["tool"]["importlinter"]["contracts"]}


def test_ruff_max_complexity_is_at_most_the_recorded_limit() -> None:
    assert ruff_lint()["mccabe"]["max-complexity"] <= MAX_COMPLEXITY, LOOSENING


def test_ruff_checks_complexity_on_top_of_its_default_rules() -> None:
    ruff = pyproject()["tool"]["ruff"]

    assert "C901" in ruff["lint"]["extend-select"], LOOSENING
    # `select` would replace Ruff's default rule set; the ignore settings drop rules from it.
    for table, settings_table in (("tool.ruff", ruff), ("tool.ruff.lint", ruff["lint"])):
        for key in ("select", "ignore", "extend-ignore", "per-file-ignores", "extend-per-file-ignores"):
            assert key not in settings_table, f"[{table}] {key} narrows the rules Ruff checks. {LOOSENING}"
    # A ruff.toml or .ruff.toml takes precedence over pyproject.toml and would bypass these settings.
    assert not (PROJECT_ROOT / "ruff.toml").exists(), LOOSENING
    assert not (PROJECT_ROOT / ".ruff.toml").exists(), LOOSENING


def test_maintainability_baseline_stays_empty() -> None:
    baseline = (PROJECT_ROOT / "maintainability-baseline.txt").read_text(encoding="utf-8")

    assert baseline.strip() == "", f"maintainability-baseline.txt lists C-ranked files. {LOOSENING}"


def test_every_recorded_import_contract_is_still_enforced() -> None:
    contracts = import_contracts()

    for name, minimum in IMPORT_CONTRACTS.items():
        assert name in contracts, f"import-linter contract {name!r} is gone. {LOOSENING}"
        contract = contracts[name]
        assert contract["type"] == minimum["type"], f"{name!r} changed type. {LOOSENING}"
        assert "ignore_imports" not in contract, f"{name!r} has ignore_imports. {LOOSENING}"
        for key in ("source_modules", "forbidden_modules"):
            dropped = set(minimum.get(key, [])) - set(contract.get(key, []))
            assert not dropped, f"{name!r} no longer lists {sorted(dropped)} in {key}. {LOOSENING}"
        if "layers" in minimum:
            kept = [layer for layer in contract["layers"] if layer in minimum["layers"]]
            assert kept == minimum["layers"], f"{name!r} dropped or reordered layers. {LOOSENING}"


def test_mutation_testing_still_covers_the_recorded_modules() -> None:
    scope = set(pyproject()["tool"]["mutmut"]["only_mutate"])

    assert scope >= MUTATION_SCOPE, f"[tool.mutmut] only_mutate dropped {sorted(MUTATION_SCOPE - scope)}. {LOOSENING}"


def test_hypothesis_ci_profile_is_still_derandomized() -> None:
    profile = settings.get_profile("ci")

    assert profile.derandomize is True, f"tests/conftest.py's `ci` profile must check the same examples every run. {LOOSENING}"
