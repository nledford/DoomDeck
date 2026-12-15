# 0002. Pydantic schemas for DoomDeck's own JSON live in `domain/`

## Status

Accepted, 2026-12-15. PR #79, issue #43.

## Context

Loaders for the JSON files DoomDeck writes parsed them by hand with `isinstance` checks, and `PresetManifest` had about 140 lines of manual parsing. `infrastructure/github_api.py` already validated GitHub responses with Pydantic models and one error formatter. Issue #43 proposed the same pattern with the schemas in `infrastructure/`.

## Decision

JSON files that DoomDeck writes and reads back are validated with Pydantic models in `domain/`, next to the type each one builds: `graphics.json`, managed mod metadata, `wad-display-names.json`, `device.json`, and `preset-manifest.json`. `domain/schemas.py` turns every validation failure into a `DoomDeckError` that lists the bad fields.

The schemas are in `domain/`, not `infrastructure/`, because each one only checks an object that is already parsed, so it does no I/O. Pydantic was already a domain dependency through `presets.py`, and schemas in `infrastructure/` would have needed new ports.

External formats that DoomDeck edits in place, Doom Runner's `options.json` and Steam VDF, stay plain dicts.

## Consequences

- Error messages for graphics and device files name each bad field.
- Managed mod metadata that is not a JSON object of text values, or not UTF-8, is treated as missing, and DoomDeck reinstalls the mod from its source after backing up the old payload.
- `tests/golden/preset-manifest.json` did not change.
