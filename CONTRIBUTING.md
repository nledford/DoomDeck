# Contributing

Thanks for helping improve DoomDeck. This project is a Python CLI for Steam Deck Doom setup automation, so changes should stay conservative, testable, and safe to rerun.

## Development Setup

Install the local development environment with uv:

```bash
uv sync --dev
```

Useful commands are available through `just`:

```bash
just --list
just check
just coverage
just analysis
just quality
just mutation
just package-check
```

The Justfile runs `uv` from your `PATH` by default. If `uv` is not on your `PATH`, set `UV=/path/to/uv` when running `just`.

## Branches, Worktrees, and Pull Requests

Use a separate worktree and branch for each independent change, based on the current `origin/master`:

```bash
git fetch origin
git worktree add --no-track -b <branch> .worktrees/<change> origin/master
cd .worktrees/<change>
uv sync --dev
```

Create worktrees under `.worktrees/` in the repository root; the directory is gitignored. Keep each worktree's virtual environment and temporary files separate. For parallel work, give each worker its own worktree and branch; integrate and verify the combined result before submitting. Do not stash, overwrite, or delete someone else's changes. Remove a worktree only after its work is safely integrated and its owner no longer needs it.

Make focused, atomic Conventional Commits and open a pull request against `master` for each coherent change. Describe the behavior, checks run, and known limitations in the PR. Do not push directly to `master`. Keep unfinished work in a draft PR, and merge only after required checks pass and the change is reviewed.

## Project Layout

- `src/doomdeck/domain/` contains rules that need no I/O: domain models, Doom/Steam Deck defaults, path layout, WAD naming policy, download trust policy, managed mod identity, Steam identifiers, and the value types that ports return.
- `src/doomdeck/application/` contains use cases, such as the install and maintenance workflows, managed mod resolution, preset manifest generation, WAD discovery, and Doom Runner options generation, plus the `typing.Protocol` ports they call in `application/ports.py` (`Clock`, `Workspace`, `SteamLibrary`, `Downloader`, `ReleaseSource`, `ModDBSource`).
- `src/doomdeck/infrastructure/` contains the adapters: Steam VDF formats, GitHub, ModDB, downloads, archives, processes, hardware probes, the system clock, and the filesystem workspace. Adapters satisfy ports structurally and do not import `application`.
- `src/doomdeck/cli.py` parses arguments into typed request objects, builds the adapters, passes them to the application use cases, and prints plans, reports, and errors. It is the only module that imports `argparse` or wires adapters together.
- `tests/` contains behavior-focused pytest tests. `tests/fakes.py` holds the test doubles for ports, and `tests/test_port_contracts.py` runs the same assertions against each fake and its real adapter.

Decide where code goes by what it knows about: rules go in `domain`, use cases and ports in `application`, file formats and external services in `infrastructure`, and argument parsing and adapter wiring in `cli.py`. Use cases write files only through the `Workspace` port, so `--dry-run` uses `DryRunWorkspace` instead of `dry_run` checks around each write. Test doubles replace ports only, and a new port needs a contract test against its fake and its real adapter.

`just architecture-check` (part of `just check` and CI) enforces this with import-linter contracts in `pyproject.toml`: imports must point inward (`cli` → `application` → `infrastructure` → `domain`), `domain` must not import process, network, archive, or filesystem-mutation modules, only `cli` may import `argparse`, and `application` must not import the Steam VDF, GitHub, ModDB, or download modules directly. Fix a broken contract by moving the code to the right layer; do not add an ignore.

## Glossary

Use these terms in code, tests, scenarios, and docs.

| Term | Meaning |
| --- | --- |
| Managed folder | The DoomDeck root (default `~/Games/Doom`) holding tools, game files, mods, configs, launchers, logs, and backups. Code: `Dirs`. |
| IWAD | A base game data file the user owns, such as `DOOM2.WAD`. DoomDeck copies IWADs into `iwads/` and never downloads them. |
| PWAD | Add-on content (maps, mods) loaded on top of an IWAD, kept in `pwads/`. |
| Managed mod | A gameplay mod DoomDeck installs and updates itself (Brutal Doom, Project Brutality). Code: `ManagedMod`. |
| Mod alias | The stable file name a managed mod is installed under (for example `brutal-doom.pk3`), whatever the downloaded file was called. |
| Mod source | Where a managed mod came from: a local file, an explicit URL, a GitHub release, or ModDB. Code: `ModSource`. |
| Preset | A named Doom Runner launch setup: engine, IWAD, mod files, config, and autoexec. Code: `Preset`. |
| Preset manifest | DoomDeck's generated `preset-manifest.json` listing every preset. Code: `PresetManifest`. |
| Content group | A labeled group of selectable presets, map packs, or mods, written to `content-groups.json` and the setup docs. The group heading is a label only; its items stay individually selectable. Code: `ContentGroup`. |
| Steam shortcut | The single non-Steam game entry that launches Doom Runner through Proton. |
| Device profile | Deck, handheld, or desktop; selects Steam Input and graphics defaults. Code: `DeviceProfile`. |
| Graphics preset | `deck`, `balanced`, `high`, or `custom` graphics defaults. |

## Testing

Run the full local suite before submitting changes:

```bash
just check
```

For packaging-sensitive changes, also run:

```bash
just package-check
```

For dependency, coverage, complexity, and maintainability checks, run:

```bash
just analysis
```

`just quality` runs the same coverage and dependency checks with calibrated complexity and maintainability gates.

`just coverage` measures branch coverage as well as line coverage. Before opening a pull request, run `just diff-coverage` to see coverage of the lines your branch changes against `origin/master` (use `just diff-coverage <ref>` for another base). On pull requests, the `Diff coverage` job writes the same report to the job summary; it is not part of the required `CI passed` check. Neither command enforces a threshold. Use uncovered changed lines and branches to find test cases you missed.

Golden files in `tests/golden/` hold the exact bytes of generated files that another program reads: the Steam Input layout and `shortcuts.vdf` (Steam), Doom Runner's `options.json`, `preset-manifest.json`, `content-groups.json`, and one UZDoom config, autoexec, and preset launcher. `tests/test_golden_files.py` generates them from a fixed synthetic managed folder with a fixed clock and writes `/DOOMDECK_ROOT` in place of the temporary managed folder path. On a mismatch the test prints a unified diff; for `shortcuts.vdf` the diff is of the parsed entries. When a change to the output is intended, rewrite the files (each rewritten file's test reports as skipped, not passed) and review the diff:

```bash
uv run pytest tests/test_golden_files.py --update-goldens
git diff tests/golden/
```

A pull request that changes a golden file must say why the output changed (see "Checks and evidence" in [AGENTS.md](AGENTS.md)). Do not put machine-specific paths, real timestamps (use `FakeClock` from `tests/fakes.py`), or real user data in golden files. Saved ModDB pages and GitHub release JSON for the parser tests live in `tests/fixtures/`; when an upstream page changes shape, update the fixture so the parser change shows up as a diff.

Property-based tests use [Hypothesis](https://hypothesis.readthedocs.io/) and live in `tests/test_*_properties.py`. Use them for invariants over broad input spaces, such as parser round-trips, path mappings, and archive path safety; use parametrized examples for finite cases. `tests/conftest.py` loads a derandomized `ci` profile, so every run checks the same examples. Set `HYPOTHESIS_PROFILE=explore` for a longer randomized search, and turn any failure it finds into an explicit regression example.

Mutation testing with [mutmut](https://github.com/boxed/mutmut) covers the domain rules in `src/doomdeck/domain/`. A full run takes a few minutes, so it is not part of `just check` or the required CI check. Run it and compare the survivors with the known equivalents with:

```bash
just mutation
just mutation-check
```

`uv run mutmut show <name>` prints the diff of one mutant, and `uv run mutmut browse` opens an interactive view. Kill a surviving mutant with a behavior test that asserts an observable result, such as a return value, a parsed value, or a `DoomDeckError` message. Leave a mutant only when it is equivalent to the original code: add its exact name to `mutation-equivalents.txt` with a `#` comment that gives the reason, and give the same reason in the PR. `just mutation-check` fails on any survived, suspicious, timed-out, or untested mutant missing from that file, and on entries in the file that no longer survive. `just mutation-results` lists every survivor. mutmut keeps its cache in `mutants/` and reruns only mutants affected by changes; delete that directory to force a full run. `just mutation-diff` mutates only the domain modules changed since `origin/master`, including uncommitted edits, and checks their survivors; pass another base ref if needed. CI runs the full set weekly (the `Mutation testing` workflow) and fails on new survivors, and runs `just mutation-diff` on pull requests that change `src/doomdeck/domain/`, `tests/`, or `pyproject.toml` (the `Mutation (changed modules)` job). Neither is a required check. The `[tool.mutmut]` section in `pyproject.toml` sets the mutated paths and the repository files copied next to the tests.

A pull request that changes behavior starts with a `test:` commit whose tests fail at run time against `master` and pass once the implementation lands. Give such a PR the `behavior` label: the `Red-first (behavior)` job then checks that the first commit after the base has the `test` type, and that the test modules it adds or changes (all of `tests/bdd` when it changes a `.feature` file) fail with test failures, not import, collection, or setup errors, against the `src/` of that commit's parent, and pass at the PR head. Run the same check locally with `just red-first` (or `just red-first <ref>` for another base). The job runs only on labeled PRs and is not part of the required `CI passed` check; the label adds this check and never skips others. Both runs use your current environment, so a PR that also changes dependencies is not isolated between them.

For GitHub Actions workflow changes, run:

```bash
just actionlint
```

## Commit Messages

DoomDeck uses Conventional Commits because Python Semantic Release reads commit history to choose the next version.

Use:

- `fix:` for bug fixes that should produce a patch release.
- `feat:` for user-facing features that should produce a minor release.
- `docs:`, `test:`, `refactor:`, `chore:`, `ci:`, `build:`, or `style:` for non-releasing changes.
- `BREAKING CHANGE:` in the commit body, or `!` in the commit type, for breaking changes.

## Releases

Do not publish manually. Releases are created by GitHub Actions after tests pass on `master`. Package versions follow Semantic Versioning; Python Semantic Release picks the next version from the Conventional Commits above and tags it as `v<version>`. The current version is in `pyproject.toml` and on the GitHub Releases page.

Python Semantic Release calculates from Git release tags, not only from the version written in `pyproject.toml`. The workflow detects detached release tags and recovers by forcing the next patch release on `master`; it refuses to reuse an existing recovery tag.

Local release previews:

```bash
just release-check
just release-dry-run
```

The release workflow may update `CHANGELOG.md`, package version metadata, and `uv.lock`. This project is not publishing to PyPI yet.

## Safety

- Do not commit Doom game files, WADs, downloaded mod archives, credentials, tokens, or user-specific Steam data.
- Keep installer behavior idempotent and rerunnable.
- Prefer behavior tests for user-visible flows and focused unit tests for parsing, archive handling, and file format logic.
