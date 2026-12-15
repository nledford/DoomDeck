# 0008. Golden files only for bytes another program reads

## Status

Accepted, 2026-12-15. PR #69, issue #44.

## Context

There were no golden files, and the refactor in #33 to #35 checked "byte-identical" output by hand. With the `Clock` port from #35, generated output is deterministic under a fixed clock, so it can be compared with stored files. Issue #44 limited golden files to output whose exact bytes another program reads.

## Decision

- `tests/golden/` holds golden files only where the exact bytes are a contract with another program: the Steam Input layout and `shortcuts.vdf` (Steam), `doomrunner-options.json` (Doom Runner), `preset-manifest.json`, `content-groups.json`, and one UZDoom config, autoexec, and launcher.
- The real use cases generate them from a synthetic managed folder with `FakeClock`. Every spelling of the temporary root becomes `/DOOMDECK_ROOT`, and a guard fails if any spelling is left.
- `pytest --update-goldens` rewrites the files and reports each rewritten test as skipped, so an update run cannot look like a passing comparison.
- A pull request that changes a golden file says why the output changed.

[CONTRIBUTING.md](../../CONTRIBUTING.md#testing) describes the update steps.

## Consequences

- A golden diff in a pull request shows the exact bytes of a generated file that changed.
- `.gitattributes` marks `tests/golden/** -text`, so Git does not convert line endings.
- The same PR added synthetic ModDB page and GitHub release fixtures under `tests/fixtures/`. The ModDB pages approximate the site's markup; they are not captured pages.
