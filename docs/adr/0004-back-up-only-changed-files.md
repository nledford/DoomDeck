# 0004. Back up a file only when its content changes

## Status

Accepted, 2026-12-15. PR #63, issue #51.

## Context

A second `doomdeck install` left file contents unchanged but still created new backups of `shortcuts.vdf`, `localconfig.vdf`, the Steam Input profile and configset, and the Brutal Doom and Project Brutality payloads. The forced Brutal Doom path copied the whole mod into `backups/` on every rerun.

## Decision

`Workspace.backup` takes `replacement`: the content about to be written (`str` or `bytes`) or a staged file that holds it. When the current file already holds those bytes, it skips the backup and returns `None`. Any real change is backed up before it is written.

Mod payloads are staged in `dest.tmp`, compared, and swapped in. The staged file is removed on any exception and is never created in a dry run.

## Consequences

- Reruns that change nothing add no backups, and a dry run reports only backups of files that would change.
- A forced reinstall of the same Brutal Doom payload no longer creates a backup.
- Writes set mode 0644, so a 0600 `localconfig.vdf` with unchanged content is reset to 0644 without a backup of its old mode.
