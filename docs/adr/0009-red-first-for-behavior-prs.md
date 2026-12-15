# 0009. Red-first TDD check for PRs labeled `behavior`

## Status

Accepted, 2026-12-15. PR #64, issue #47.

## Context

AGENTS.md asks a pull request that changes behavior to start with a `test:` commit whose tests fail at run time. Nothing checked it, and a test that fails at import or in setup looks red without proving anything about the behavior.

## Decision

`scripts/check_red_first.py` runs as `just red-first [base]` locally and as the `Red-first (behavior)` job on pull requests labeled `behavior`. It checks that:

- the first non-merge commit after the base is a `test:` commit;
- the test files that commit adds or changes fail against the parent commit's `src/` with real test failures (exit 1, at least one failure, no collection or setup errors, read from JUnit XML);
- the same tests pass at the head.

The job is not part of the required `CI passed` check. A label only adds checks; it never skips one.

## Consequences

- Refactors, docs, and build changes need no label.
- The check runs only when the label is set, so an unlabeled behavior change is not checked.
- The workflow uses `pull_request` with read-only `contents`, and untrusted values reach shell steps only through `env:`.

[CONTRIBUTING.md](../../CONTRIBUTING.md#testing) describes how to run the check.
