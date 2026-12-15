# 0006. Read Valve's text VDF escapes; write only `\\` and `\"`

## Status

Accepted, 2026-12-15. PR #62, issue #54.

## Context

The text VDF parser in `infrastructure/steam_compat.py` turned any `\X` escape into `X`, so `\n` loaded as the letter `n`. Valve's KeyValues reader, in the escape mode Steam uses for files such as `config.vdf`, translates `\n \t \v \b \r \f \a \\ \? \' \"` (source-sdk-2013 `src/tier1/utlbuffer.cpp`). ValvePython/vdf, SteamKit2, and ValveKeyValue read these escapes the same way. Valve's writer, `KeyValues::WriteConvertedString`, escapes backslash and quote and leaves newlines and tabs raw.

## Decision

- The parser uses Valve's escape table.
- An unknown escape loads as the escaped character (`\q` loads as `q`), as in SteamKit2. Valve's reader would truncate the string at a NUL, which loses data.
- The writer escapes only `\` and `"`.

## Consequences

- Steam never writes `\n`, `\t`, `\v`, `\b`, `\r`, `\f`, or `\a`, so loading and saving a Steam-written file gives the same bytes as before.
- No public sample settles the escape mode of `localconfig.vdf` or Steam Input configsets; the comment in `steam_compat.py` says so.
- A value with single backslashes in a file that does not use escape mode (`C:\new`) is still corrupted on load.
