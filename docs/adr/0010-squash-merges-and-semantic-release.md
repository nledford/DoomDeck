# 0010. Squash-only merges that keep commit subjects for semantic-release

## Status

Accepted. Repository merge settings on GitHub, and `parse_squash_commits` in `pyproject.toml` (added in commit 9bcc021, 2026-05-31). No pull request or issue records this decision.

## Context

Python Semantic Release picks the next version from Conventional Commit types on `master`: `fix:` and `perf:` give a patch release and `feat:` a minor one. A pull request often has several commits, for example a `test:` commit followed by a `fix:` commit. If the squash commit kept only the pull request title, a `fix:` inside a `refactor:` PR would never produce a release.

## Decision

- The repository allows squash merges only; merge commits and rebase merges are disabled.
- The squash commit title is the commit or PR title (`COMMIT_OR_PR_TITLE`), and the body lists the branch's commit messages (`COMMIT_MESSAGES`), one `* type: subject` line per commit.
- `[tool.semantic_release.commit_parser_options]` sets `parse_squash_commits = true`, so semantic-release reads each commit in the squash body as its own commit.

## Consequences

- Every branch commit subject must be a Conventional Commit, since each one counts toward the release type.
- `master` has one commit per pull request.
- The settings live on GitHub, not in the repository; changing them there changes how releases are calculated.
