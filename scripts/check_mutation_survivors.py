"""Gate mutmut results against the known-equivalent mutants.

`check` reads `mutmut results` output (stdin by default) and fails on every survived,
suspicious, or untested mutant missing from mutation-equivalents.txt. A mutant that times
out made the tests hang, so it counts as detected, as in mutmut's own score; the summary
reports how many timed out.
Equivalents listed in that file that mutmut no longer reports as survivors are stale
and fail too, so the list stays accurate.

`changed-modules BASE` prints the module of each changed Python file (committed since
BASE or uncommitted) that `[tool.mutmut] only_mutate` covers, one per line.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

FAILING_STATUSES = frozenset({"survived", "suspicious", "no tests"})


@dataclass(frozen=True)
class Report:
    unexpected: list[tuple[str, str]]
    stale: list[str]
    timeouts: int = 0

    @property
    def ok(self) -> bool:
        return not self.unexpected and not self.stale


def parse_results(lines: Iterable[str]) -> dict[str, str]:
    """Map mutant name to status for each `name: status` line of `mutmut results`."""
    statuses: dict[str, str] = {}
    for line in lines:
        name, sep, status = line.strip().rpartition(": ")
        if sep and name and " " not in name:
            statuses[name] = status.strip()
    return statuses


def parse_equivalents(lines: Iterable[str]) -> set[str]:
    """Read mutant names, ignoring blank lines and `#` comments."""
    names: set[str] = set()
    for line in lines:
        name = line.split("#", 1)[0].strip()
        if name:
            names.add(name)
    return names


def compare(statuses: dict[str, str], equivalents: set[str], modules: list[str]) -> Report:
    """Compare survivors with equivalents, limited to mutants under `modules` when given."""

    def in_scope(name: str) -> bool:
        # A mutant name is "<module>.<mangled function>", and the mangled part has no dots.
        return not modules or name.rpartition(".")[0] in modules

    survivors = {
        name: status for name, status in statuses.items() if status in FAILING_STATUSES and in_scope(name)
    }
    unexpected = sorted((name, status) for name, status in survivors.items() if name not in equivalents)
    stale = sorted(name for name in equivalents if in_scope(name) and name not in survivors)
    timeouts = sum(1 for name, status in statuses.items() if status == "timeout" and in_scope(name))
    return Report(unexpected=unexpected, stale=stale, timeouts=timeouts)


def format_report(report: Report) -> str:
    lines: list[str] = []
    if report.timeouts:
        lines.append(f"{report.timeouts} mutants timed out; a hang counts as detected.")
    if report.ok:
        lines.append("No mutants survived except the listed equivalents.")
        return "\n".join(lines)
    if report.unexpected:
        lines.append("Surviving mutants not listed in mutation-equivalents.txt:")
        lines.extend(f"  {name}: {status}" for name, status in report.unexpected)
        lines.append("Kill each with a behavior test, or list it with a reason if it is equivalent.")
    if report.stale:
        lines.append("Stale entries in mutation-equivalents.txt (no longer surviving):")
        lines.extend(f"  {name}" for name in report.stale)
    return "\n".join(lines)


def changed_modules(paths: Iterable[str], only_mutate: list[str], source_root: str) -> list[str]:
    """Map changed `.py` paths inside the mutation scope to dotted module names."""
    modules: set[str] = set()
    prefix = source_root.rstrip("/") + "/"
    for path in paths:
        if not path.endswith(".py") or not path.startswith(prefix):
            continue
        if not any(fnmatch.fnmatch(path, pattern) for pattern in only_mutate):
            continue
        module = path[len(prefix) : -len(".py")].replace("/", ".")
        modules.add(module.removesuffix(".__init__"))
    return sorted(modules)


def _has_functions(path: Path) -> bool:
    """mutmut only mutates function bodies, and `mutmut run` fails on a filter that matches nothing."""
    if not path.is_file():
        return False
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) for node in ast.walk(tree))


def _git_lines(*args: str) -> list[str]:
    output = subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout
    return [line for line in output.splitlines() if line]


def _changed_modules_main(base: str, pyproject: Path) -> int:
    config = tomllib.loads(pyproject.read_text(encoding="utf-8"))["tool"]["mutmut"]
    paths = {
        *_git_lines("diff", "--name-only", f"{base}...HEAD"),
        *_git_lines("diff", "--name-only", "HEAD"),
        *_git_lines("ls-files", "--others", "--exclude-standard"),
    }
    paths = {path for path in paths if path.endswith(".py") and _has_functions(Path(path))}
    source_root = config.get("source_paths", ["src/"])[0]
    for module in changed_modules(paths, config.get("only_mutate", []), source_root):
        print(module)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="compare mutmut results with the equivalents")
    check.add_argument("--results", type=Path, help="mutmut results output (default: stdin)")
    check.add_argument("--equivalents", type=Path, default=Path("mutation-equivalents.txt"))
    check.add_argument(
        "--module", action="append", default=[], help="limit to mutants of this module, e.g. doomdeck.domain.wads"
    )
    changed = commands.add_parser("changed-modules", help="list changed modules in the mutation scope")
    changed.add_argument("base", help="git ref to compare with, e.g. origin/master")
    changed.add_argument("--pyproject", type=Path, default=Path("pyproject.toml"))
    args = parser.parse_args(argv)

    if args.command == "changed-modules":
        return _changed_modules_main(args.base, args.pyproject)

    results_text = args.results.read_text(encoding="utf-8") if args.results else sys.stdin.read()
    report = compare(
        parse_results(results_text.splitlines()),
        parse_equivalents(args.equivalents.read_text(encoding="utf-8").splitlines()),
        args.module,
    )
    print(format_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
