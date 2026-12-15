# 0012. Styled output only on an interactive terminal

## Status

Accepted, 2026-12-15.

## Context

DoomDeck prints its plans and validation reports to stdout and its log lines to stderr as plain text, and a download shows nothing between its `Download:` log line and the next step. On a Steam Deck in Desktop Mode, a long report is hard to scan for `[FAIL]` lines, and a large mod archive looks like a hang.

The same output also goes to pipes, scripts, CI logs, and the log file under `<root>/logs`, and the tests compare it as text. Styling must not change any of those.

Options considered:

- Hand-written ANSI codes. That needs DoomDeck's own terminal detection, `NO_COLOR` handling, and a redraw loop for progress bars.
- `rich.logging.RichHandler` for log lines. It adds time and level columns and wraps long messages at the terminal width, so a path in a log line breaks across lines and does not copy cleanly.
- rich's `Console` with a small log handler that keeps the `LEVEL: message` format. This is the chosen option.

## Decision

- `cli.py` asks `terminal_console` in `infrastructure/terminal.py` for a rich `Console` for each stream. It returns one only when the stream's `isatty()` is true and rich does not consider the terminal dumb (`TERM=dumb` or `unknown`). Otherwise `cli.py` prints exactly what it printed before rich was added. `FORCE_COLOR` and similar variables cannot style a pipe, because `isatty()` is checked first.
- On a terminal, the words do not change; only styles are added. The plan, the validation report (`[PASS]` green, `[WARN]` yellow, `[FAIL]` red), and the level of each log line are styled. With the styles removed, the text equals the piped output. rich drops all color when `NO_COLOR` is set. Markup and highlighting are off, and soft wrapping leaves long lines for the terminal to wrap.
- `ConsoleLogHandler` writes `LEVEL: message` with the level styled. The log file handler is unchanged and always writes plain `%(asctime)s %(levelname)s %(message)s` lines.
- `download_url` and `HttpDownloader` accept an optional `DownloadProgress` observer. It receives the file name, the `Content-Length` total if there is one, and the size of each chunk after it is written, and `finish` runs even when the download fails. It never sees the bytes, so HTTPS, host, size, and digest checks are unchanged. `cli.py` passes `TerminalDownloadProgress`, a transient rich progress bar on stderr, only when stderr is a terminal. The `Downloader` port does not change; application code does not know about progress.
- Application and domain code keep using `logging` and plain strings. The import-linter contract "Only the CLI and infrastructure render to the terminal" forbids `doomdeck.application` and `doomdeck.domain` from importing `rich`.

## Consequences

- rich, markdown-it-py, mdurl, and pygments are runtime dependencies in `requirements-runtime.lock`, which `install.sh` installs with hashes.
- `infrastructure/terminal.py` imports rich only after `terminal_console` finds a terminal, so a piped run does not pay the 10 to 25 ms that importing `rich.console` and `rich.progress` costs. A test runs a piped command under `-X importtime` and checks that no rich module loads.
- `tests/test_terminal_output_behavior.py` holds the piped output of `install --dry-run`, `validate --dry-run`, and a download, captured before this change, as exact text. Terminal tests replace stdout and stderr with streams whose `isatty()` is true, and compare the output with its styles removed against the piped output.
- A terminal that reports `isatty()` but cannot show ANSI styles, and does not set `TERM=dumb`, shows escape codes. Setting `NO_COLOR` removes the colors but keeps bold and dim styles; piping the output through `cat` removes all styling.
- Errors that `main` prints (`ERROR:` and `UNEXPECTED ERROR:`) stay plain.
- A write to a closed terminal fails as it does with plain output. DoomDeck's console raises `BrokenPipeError` instead of rich's default, which redirects stdout to `/dev/null` and exits with status 1, and `ConsoleLogHandler` passes any formatting or write error to `logging`'s `handleError`, as `StreamHandler` does.
