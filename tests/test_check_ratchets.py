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
# Ruff's default rule set plus complexity; `select`, if present, must still cover each of these.
REQUIRED_RUFF_RULES = ("E4", "E7", "E9", "F", "C901")
RUFF_DEFAULT_SELECT = ["E4", "E7", "E9", "F"]
RUFF_IGNORE_KEYS = ("ignore", "extend-ignore", "per-file-ignores", "extend-per-file-ignores")
# Every Ruff ignore the maintainer has approved, as `code` or `glob:code`. Adding one is a loosening.
APPROVED_RUFF_IGNORES: set[str] = set()
MUTATION_SCOPE = {
    "src/doomdeck/domain/*",
    "src/doomdeck/application/content_groups.py",
    "src/doomdeck/application/docs.py",
    "src/doomdeck/application/doomrunner.py",
    "src/doomdeck/application/doomrunner_validation.py",
    "src/doomdeck/application/graphics.py",
    "src/doomdeck/application/install.py",
    "src/doomdeck/application/launchers.py",
    "src/doomdeck/application/maintenance.py",
    "src/doomdeck/application/managed_mods.py",
    "src/doomdeck/application/mod_resolution.py",
    "src/doomdeck/application/moddb_wads.py",
    "src/doomdeck/application/restore.py",
    "src/doomdeck/application/self_update.py",
    "src/doomdeck/application/steam.py",
    "src/doomdeck/application/steam_discovery.py",
    "src/doomdeck/application/steam_input.py",
    "src/doomdeck/application/uzdoom.py",
    "src/doomdeck/application/validation.py",
    "src/doomdeck/application/validation_content.py",
    "src/doomdeck/application/validation_files.py",
    "src/doomdeck/application/validation_items.py",
    "src/doomdeck/application/validation_steam.py",
    "src/doomdeck/application/validation_uzdoom.py",
    "src/doomdeck/application/wads.py",
    "src/doomdeck/application/windows_apps.py",
}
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
    "Only the CLI and infrastructure render to the terminal": {
        "type": "forbidden",
        "source_modules": ["doomdeck.application", "doomdeck.domain"],
        "forbidden_modules": ["rich"],
    },
}


def ruff_lint() -> dict[str, Any]:
    return pyproject()["tool"]["ruff"]["lint"]


def import_contracts() -> dict[str, dict[str, Any]]:
    return {contract["name"]: contract for contract in pyproject()["tool"]["importlinter"]["contracts"]}


def test_ruff_max_complexity_is_at_most_the_recorded_limit() -> None:
    assert ruff_lint()["mccabe"]["max-complexity"] <= MAX_COMPLEXITY, LOOSENING


def ruff_tables() -> list[dict[str, Any]]:
    # Ruff still reads lint settings placed directly under [tool.ruff].
    ruff = pyproject()["tool"]["ruff"]
    return [ruff, ruff.get("lint", {})]


def uncovered_ruff_rules(tables: list[dict[str, Any]]) -> list[str]:
    """Return the required rules the selection misses; a selector covers every code it prefixes."""
    select = next((table["select"] for table in reversed(tables) if "select" in table), RUFF_DEFAULT_SELECT)
    selectors = [*select, *(code for table in tables for code in table.get("extend-select", []))]
    return [rule for rule in REQUIRED_RUFF_RULES if not any(s == "ALL" or rule.startswith(s) for s in selectors)]


def unapproved_ruff_ignores(tables: list[dict[str, Any]]) -> list[str]:
    ignores = set()
    for table in tables:
        for key in RUFF_IGNORE_KEYS:
            value = table.get(key, [])
            if isinstance(value, dict):
                ignores |= {f"{glob}:{code}" for glob, codes in value.items() for code in codes}
            else:
                ignores |= set(value)
    return sorted(ignores - APPROVED_RUFF_IGNORES)


def test_ruff_selection_still_covers_the_default_rules_and_complexity() -> None:
    missing = uncovered_ruff_rules(ruff_tables())

    assert missing == [], f"Ruff no longer checks {missing}. {LOOSENING}"


def test_ruff_ignores_only_rules_the_maintainer_approved() -> None:
    unapproved = unapproved_ruff_ignores(ruff_tables())

    assert unapproved == [], f"Ruff ignores {unapproved}, which APPROVED_RUFF_IGNORES does not list. {LOOSENING}"


def test_no_ruff_config_file_overrides_pyproject() -> None:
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


def pytest_addopts() -> list[str]:
    return pyproject()["tool"]["pytest"]["ini_options"]["addopts"]


def test_tests_still_block_network_sockets() -> None:
    addopts = pytest_addopts()

    assert "--disable-socket" in addopts, f"pytest-socket no longer blocks the network in tests. {LOOSENING}"
    assert not any(option.startswith("--allow-hosts") for option in addopts), f"tests may reach hosts. {LOOSENING}"


MAX_TEST_TIMEOUT_SECONDS = 60


def test_every_test_still_has_a_timeout() -> None:
    timeout = float(pyproject()["tool"]["pytest"]["ini_options"]["timeout"])

    assert 0 < timeout <= MAX_TEST_TIMEOUT_SECONDS, f"pytest-timeout allows {timeout} seconds per test. {LOOSENING}"


def test_tests_still_run_in_random_order() -> None:
    addopts = pytest_addopts()

    # `-p no:randomly` may be one option or two.
    assert not any(option.endswith("no:randomly") for option in addopts), f"pytest-randomly is off. {LOOSENING}"
    assert "--randomly-dont-reorganize" not in addopts, f"pytest-randomly no longer shuffles the tests. {LOOSENING}"
