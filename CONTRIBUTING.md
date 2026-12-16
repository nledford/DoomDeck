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

DoomDeck has four layers: `src/doomdeck/domain/` (rules with no I/O), `src/doomdeck/application/` (use cases and the ports they call), `src/doomdeck/infrastructure/` (file formats, websites, and operating system details), and `src/doomdeck/cli.py` (argument parsing and adapter wiring). Decide where code goes by what it knows about. `just architecture-check` enforces the boundaries; fix a broken contract by moving the code, not by adding an ignore. [docs/architecture.md](docs/architecture.md) describes the layers, the ports and their adapters and test doubles, and the import-linter contracts. The architecture decision records in [docs/adr/](docs/adr/README.md) explain why DoomDeck made its design decisions; add one in the pull request that makes a new decision.

Behavior-focused pytest tests live in `tests/`, and Given/When/Then scenarios live in `features/` with step definitions in `tests/bdd/`.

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

pytest runs every test with three guards, set under `[tool.pytest.ini_options]` in `pyproject.toml`:

- [pytest-socket](https://github.com/miketheman/pytest-socket) blocks the network. A test that opens a TCP socket or looks up a host name fails with `SocketBlockedError`; give it a fake instead, as `tests/fakes.py` does for downloads. If a test truly needs a socket, mark it `@pytest.mark.enable_socket` with a comment that says why.
- [pytest-timeout](https://github.com/pytest-dev/pytest-timeout) fails a test that runs longer than 60 seconds. The slowest test takes a few seconds, so a timeout means a hang.
- [pytest-randomly](https://github.com/pytest-dev/pytest-randomly) runs the tests in a random order and prints the seed in the header (`Using --randomly-seed=N`). A test that fails only in some orders depends on another test: rerun it with `--randomly-seed=N` (or `--randomly-seed=last`) and fix the shared state. `-p no:randomly` runs the tests in file order. The order does not change the Hypothesis examples below.

`just check` also runs `just typos`, which checks spelling with [typos](https://github.com/crate-ci/typos). Settings are under `[tool.typos]` in `pyproject.toml`; add a word that typos flags wrongly to `extend-identifiers` or `extend-words` there with a comment.

`just coverage` measures branch coverage as well as line coverage. Before opening a pull request, run `just diff-coverage` to see coverage of the lines your branch changes against `origin/master` (use `just diff-coverage <ref>` for another base). On pull requests, the Python 3.14 test job runs the suite with `just coverage-xml` and uploads `coverage.xml`, and the `Diff coverage` job writes the report from that file to the job summary with `just diff-coverage-report`, without running the tests again; it is not part of the required `CI passed` check. Locally, `just coverage-xml` followed by `just diff-coverage-report` gives the same report. Neither command enforces a threshold. Use uncovered changed lines and branches to find test cases you missed.

Golden files in `tests/golden/` hold the exact bytes of generated files that another program reads: the Steam Input layout and `shortcuts.vdf` (Steam), Doom Runner's `options.json`, `preset-manifest.json`, `content-groups.json`, and one UZDoom config, autoexec, and preset launcher. `tests/test_golden_files.py` generates them from a fixed synthetic managed folder with a fixed clock and writes `/DOOMDECK_ROOT` in place of the temporary managed folder path. On a mismatch the test prints a unified diff; for `shortcuts.vdf` the diff is of the parsed entries. When a change to the output is intended, rewrite the files (each rewritten file's test reports as skipped, not passed) and review the diff:

```bash
uv run pytest tests/test_golden_files.py --update-goldens
git diff tests/golden/
```

A pull request that changes a golden file must say why the output changed (see "Checks and evidence" in [AGENTS.md](AGENTS.md)). Do not put machine-specific paths, real timestamps (use `FakeClock` from `tests/fakes.py`), or real user data in golden files. Saved ModDB pages and GitHub release JSON for the parser tests live in `tests/fixtures/`; when an upstream page changes shape, update the fixture so the parser change shows up as a diff.

Property-based tests use [Hypothesis](https://hypothesis.readthedocs.io/) and live in `tests/test_*_properties.py`. Use them for invariants over broad input spaces, such as parser round-trips, path mappings, and archive path safety; use parametrized examples for finite cases. `tests/conftest.py` loads a derandomized `ci` profile, so every run checks the same examples. Set `HYPOTHESIS_PROFILE=explore` for a longer randomized search, and turn any failure it finds into an explicit regression example.

Mutation testing with [mutmut](https://github.com/boxed/mutmut) covers the domain rules in `src/doomdeck/domain/` and the application use cases listed in `[tool.mutmut] only_mutate` in `pyproject.toml`; an application module joins that list once its survivors are killed or listed as equivalents. A fresh full run takes about 17 minutes, so it is not part of `just check` or the required CI check. Run it and compare the survivors with the known equivalents with:

```bash
just mutation
just mutation-check
```

`uv run mutmut show <name>` prints the diff of one mutant, and `uv run mutmut browse` opens an interactive view. Kill a surviving mutant with a behavior test that asserts an observable result, such as a return value, a parsed value, or a `DoomDeckError` message. Leave a mutant only when it is equivalent to the original code: add its exact name to `mutation-equivalents.txt` with a `#` comment that gives the reason, and give the same reason in the PR. `just mutation-check` fails on any survived, suspicious, or untested mutant missing from that file, and on entries in the file that no longer survive. A mutant that makes the tests hang times out and counts as detected; the check prints how many did. `just mutation-results` lists every survivor. mutmut keeps its cache in `mutants/` and reruns only mutants affected by changes; delete that directory to force a full run. `just mutation-diff` mutates only the in-scope modules changed since `origin/master`, including uncommitted edits, and checks their survivors; pass another base ref if needed. CI runs the full set weekly (the `Mutation testing` workflow) and fails on new survivors, and runs `just mutation-diff` on pull requests that change `src/`, `tests/`, or `pyproject.toml` (the `Mutation (changed modules)` job); the recipe picks the changed modules in the mutation scope and does nothing when there are none, so a module added to `only_mutate` needs no workflow change. Neither is a required check. The `[tool.mutmut]` section in `pyproject.toml` sets the mutated paths and the repository files copied next to the tests.

A pull request that changes behavior starts with a `test:` commit whose tests fail at run time against `master` and pass once the implementation lands. Give such a PR the `behavior` label: the `Red-first (behavior)` job then checks that the first commit after the base has the `test` type, and that the test modules it adds or changes (all of `tests/bdd` when it changes a `.feature` file) fail with test failures, not import, collection, or setup errors, against the `src/` of that commit's parent, and pass at the PR head. Run the same check locally with `just red-first` (or `just red-first <ref>` for another base). The job runs only on labeled PRs and is not part of the required `CI passed` check; the label adds this check and never skips others. Both runs use your current environment, so a PR that also changes dependencies is not isolated between them.

For GitHub Actions workflow or Dependabot changes, run:

```bash
just actionlint
just dependabot-check
just zizmor
```

`just dependabot-check` validates `.github/dependabot.yml` against the Dependabot schema bundled with [check-jsonschema](https://check-jsonschema.readthedocs.io/).

Jobs install uv and just and sync the dependencies through the local composite action in `.github/actions/setup/action.yml`, so change the uv or just setup there. Each job checks out the repository before it runs the action, because GitHub reads a local action from the checkout. actionlint checks only the workflows; zizmor audits the action too. Dependabot reads `.github/actions/*` as well as the workflows, because its `/` directory covers only `.github/workflows`.

`just zizmor` runs the [zizmor](https://docs.zizmor.sh/) security audits offline. Fix a finding in the workflow; when a finding is acceptable, put `# zizmor: ignore[<audit>]` on the flagged line with a comment above it that says why.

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
