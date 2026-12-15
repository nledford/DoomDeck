# 0003. Detect running programs by process name, not command-line substrings

## Status

Accepted, 2026-12-15. PR #76, issue #71.

## Context

`install` and `install-wads` refuse to run while Doom Runner or Steam is running. The check ran `pgrep -fa .` and looked for substrings such as `DoomRunner.exe` or `/steam` anywhere in a process's command line. Any unrelated process that mentioned the name matched: `grep DoomRunner.exe`, an editor with `DoomRunner Setup.txt` open, or any Proton game under the Steam folder. Tests used the real detector, so one such process on the host failed 25 of 41 tests in `tests/test_invariants_behavior.py`.

## Decision

`is_process_running` in `infrastructure/processes.py` reads `/proc/<pid>/comm` and `/proc/<pid>/cmdline`. A process matches when its kernel name, or the basename of argv[0] after skipping Wine loaders, equals a program name: `DoomRunner.exe` or `DoomRunner` for Doom Runner, `steam` or `steamwebhelper` for Steam. Windows paths such as `Z:\…\DoomRunner.exe` are handled. An empty cmdline never matches.

`cli.py` passes the detector to the use cases as `process_detector`, and `application/` no longer imports `infrastructure.processes`.

## Consequences

- `comm` is needed for `steamwebhelper`, because Chromium joins its command line into one string.
- An autouse fixture in `tests/conftest.py` makes CLI runs see nothing running; tests marked `real_process_detection` use the real detector.
- The process shapes come from the Wine, Proton, Chromium, and Steam sources. Detection was not observed on a machine with Steam running.
