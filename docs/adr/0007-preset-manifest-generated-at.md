# 0007. Keep `generated_at` and leave an unchanged preset manifest untouched

## Status

Accepted, 2026-12-15. PR #80, issue #74.

## Context

A rerun of `doomdeck install` with no changes left every file byte-identical except `preset-manifest.json`, which was rewritten only to update `generated_at`. Installs should be idempotent. Issue #74 offered two fixes: keep the previous `generated_at` when nothing else changed, or drop the field.

## Decision

Keep the field. `write_preset_manifest` in `application/launchers.py` renders the new manifest with the previous `generated_at`. If the result matches the file byte for byte, it logs "Preset manifest already current" and writes nothing. Any other change writes the manifest with the new time.

The field is not dropped: nothing in DoomDeck reads it, but the schema requires it, so older DoomDeck versions could not read a manifest without it.

## Consequences

- An unchanged rerun does not write, back up, or change the mtime of `preset-manifest.json`.
- `generated_at` is the time of the last real change, not of the last run.
- The golden files did not change.
