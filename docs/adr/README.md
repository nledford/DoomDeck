# Architecture decision records

An architecture decision record (ADR) states one design decision DoomDeck made, why, and what follows from it. The code and [docs/architecture.md](../architecture.md) say how things are; an ADR says why they are that way, so a later change does not undo the decision by accident.

## When to write one

Write an ADR in the pull request that makes a design decision a later contributor could reasonably reverse without knowing the reason. Examples are a layer or port boundary, a file format rule, a matching rule that trades one kind of error for another, a test policy, or a repository setting that the release process depends on. A bug fix or feature that follows existing decisions does not need one.

To change a decision, write a new ADR. Set the old one's status to `Superseded by NNNN` and leave the rest of its text as it was.

## Numbering and file names

ADRs are numbered in the order they are written, starting at `0001`, with four digits. The file name is the number and a short slug: `0003-process-detection-by-program-name.md`. Numbers are never reused.

## Template

```markdown
# NNNN. Decision in a few words

## Status

Accepted, YYYY-MM-DD. PR #N, issue #N.

## Context

The problem, the forces on it, and the options considered.

## Decision

What DoomDeck does, stated as a rule.

## Consequences

What follows, including the costs and the known gaps.
```

Keep each ADR short and factual. Cite the pull requests and issues it comes from, and link the owning document instead of repeating its facts.

## Index

| ADR | Decision |
| --- | --- |
| [0001](0001-ports-and-adapters.md) | Ports and adapters with layers enforced by import-linter |
| [0002](0002-pydantic-schemas-for-owned-json.md) | Pydantic schemas for DoomDeck's own JSON live in `domain/`; external formats stay plain dicts |
| [0003](0003-process-detection-by-program-name.md) | Detect running programs by process name, not command-line substrings |
| [0004](0004-back-up-only-changed-files.md) | Back up a file only when its content changes |
| [0005](0005-content-group-term-matching.md) | Whole-word matching for short content-group terms, relative to the managed folder |
| [0006](0006-text-vdf-escapes.md) | Read Valve's text VDF escapes; write only `\\` and `\"` |
| [0007](0007-preset-manifest-generated-at.md) | Keep `generated_at` and leave an unchanged preset manifest untouched |
| [0008](0008-golden-files.md) | Golden files only for bytes another program reads |
| [0009](0009-red-first-for-behavior-prs.md) | Red-first TDD check for PRs labeled `behavior` |
| [0010](0010-squash-merges-and-semantic-release.md) | Squash-only merges that keep commit subjects for semantic-release |
| [0011](0011-isolated-tests-in-random-order.md) | Tests run offline, time-limited, and in random order |
| [0012](0012-styled-output-only-on-a-terminal.md) | Styled output and download progress only on an interactive terminal; pipes and log files stay plain |
