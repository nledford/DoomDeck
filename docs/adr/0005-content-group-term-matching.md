# 0005. Whole-word matching for short content-group terms, relative to the managed folder

## Status

Accepted, 2026-12-15. PR #68, issues #61 and #66.

## Context

Content groups are assigned by matching group terms against an item's name and folders. Two problems came from the golden-file work in #69:

- #61: terms were matched against every folder of the absolute path, including the user's home. A home folder named `mattc` matched "tc" and put the Vanilla Doom and UZDoom presets in "total conversions".
- #66: terms were matched as substrings, so `Watchtower` and `Pitch Black` went to total conversions, `ghostly` to music, `Hudson` to visors, and `burgundy` to weapon mods.

## Decision

- Only folders inside the managed folder count. An item outside it is grouped by its own name.
- The short or ambiguous terms in `WHOLE_WORD_TERMS` in `application/content_groups.py` (`tc`, `ost`, `hud`, `gun`, `visor`, `visors`, `midi`) match only as whole words or plurals. They are checked in the name as written and after splitting at glued acronyms, camel case, and version suffixes (`HUDLite`, `LiteHUDv2.1`, `SIGILv1_21`).
- All other terms match as substrings, as before, so `weaponmods`, `texturepacks`, and `mapsets` keep their groups.

## Consequences

- Grouping no longer depends on where the managed folder is.
- Guncaster and supershotgun now go to "Other"; fixing `burgundy` requires that.
- Existing installs get corrected groups on the next `install` or `install-wads`.
- A new short term that causes false matches belongs in `WHOLE_WORD_TERMS`.
