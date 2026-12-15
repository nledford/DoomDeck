# Architecture

DoomDeck uses ports and adapters. Use cases call `typing.Protocol` ports, infrastructure adapters satisfy those ports, and `cli.py` wires the adapters to the use cases. This page owns the facts about the layers, the ports, and how tests replace them; [CONTRIBUTING.md](../CONTRIBUTING.md) and [AGENTS.md](../AGENTS.md) link here. [ADR 0001](adr/0001-ports-and-adapters.md) records why, and the other records in [docs/adr/](adr/README.md) cover later design decisions.

## Layers

Decide where code goes by what it knows about.

| Location | What the code knows about | Examples |
| --- | --- | --- |
| `src/doomdeck/domain/` | Rules that need no I/O. | `Dirs` and the managed folder layout, WAD names, presets and the preset manifest, managed mod identity, the download trust policy, Steam identifiers, Proton paths, timestamp formats, the Pydantic schemas for DoomDeck's own JSON files, and the value types that ports return. |
| `src/doomdeck/application/` | What to do, in what order, and with which messages. | The install, install-wads, validate, backup, clean, restore, and self-update use cases; managed mod resolution; content groups; Doom Runner and UZDoom config generation; and the ports in `application/ports.py`. |
| `src/doomdeck/infrastructure/` | A file format, a website, a protocol, or an operating system detail. | Binary and text VDF, Steam Input layouts, the GitHub API, ModDB pages, HTTP downloads, archives, `/proc` process detection, hardware probes, the system clock, filesystem writes, and terminal styling and download progress bars. |
| `src/doomdeck/cli.py` | Command-line arguments and which adapter to use. | Argument parsing, request objects, adapter construction, and printing plans, reports, and errors. |

- Rules and invariants live in `domain/` on the type that owns them. Outside input (arguments, JSON and VDF files, HTTP responses, archive members) is parsed into typed values where it enters, and inner layers take those types.
- Use cases write files, read the time, and reach Steam files, GitHub, ModDB, and downloads only through ports. Other infrastructure helpers that have no port, such as archive extraction, file hashing, hardware probes, and `run_command`, may be imported by `application/` directly; the contracts below allow it.
- Adapters satisfy ports structurally and never import `application`.
- Application code never receives `argparse.Namespace`. `cli.py` turns arguments into request objects such as `InstallRequest`, `ModRequest`, and `SelfUpdateRequest`, or into plain values.

## Ports

All ports live in `src/doomdeck/application/ports.py`. Each has a real adapter in `src/doomdeck/infrastructure/` and a test double in `tests/fakes.py`.

| Port | What it does | Adapter | Test double |
| --- | --- | --- | --- |
| `Clock` | Returns the current local time for backup stamps, log names, and generated metadata. | `SystemClock` (`clock.py`) | `FakeClock`, fixed at `FIXED_NOW`. |
| `Workspace` | Creates directories, writes and copies files, removes paths, backs up a file before a change, and runs multi-step changes such as archive extraction. | `FileWorkspace` and `DryRunWorkspace` (`files.py`) | No fake. Tests run the real adapters on temporary paths through `file_workspace()` and `dry_run_workspace()`; `RecordingWorkspace` wraps one and records each call. |
| `SteamLibrary` | Reads and updates `shortcuts.vdf`, compatibility-tool mappings in `localconfig.vdf`, and Steam Input configsets, and renders the Steam Input layout. Methods return rendered contents; callers write them through a `Workspace`. | `VdfSteamLibrary` (`steam_library.py`, built on `binary_vdf.py`, `steam_shortcuts.py`, `steam_compat.py`, and `steam_input_vdf.py`) | `FakeSteamLibrary`, which keeps the same state in small JSON documents. |
| `Downloader` | Fetches a URL into a file with HTTPS, host, size, and digest checks, and reuses an existing file unless forced. | `HttpDownloader` (`downloads.py`) | `FakeDownloader`, which serves fixed bytes per URL with the same host and integrity checks. |
| `ReleaseSource` | Picks GitHub release assets and resolves commit SHAs. | `GitHubReleaseSource` (`github_releases.py`, with payload schemas in `github_api.py`) | `FakeReleaseSource` |
| `ModDBSource` | Picks Brutal Doom and WAD downloads from ModDB pages. | `ModDBPageSource` (`moddb.py`) | `FakeModDBSource` |

`UpstreamSources` in `application/mod_resolution.py` groups a `Downloader`, a `ReleaseSource`, and a `ModDBSource` for the install use cases.

Two collaborators are plain callables instead of protocols:

- `ProcessDetector` (`Callable[[list[str]], bool]`, in `application/doomrunner.py`) answers whether Doom Runner or Steam is running. The real one is `is_process_running` in `infrastructure/processes.py`. It matches `/proc/<pid>/comm` and the basename of argv[0] after Wine loaders against program names.
- `SteamOSDetector` (`Callable[[], tuple[bool, str]]`, in `application/validation_files.py`) reports whether the host looks like SteamOS. The real one is `detect_steamos` in `application/steam_discovery.py`.

Two rules follow from the ports:

- Write files through `Workspace`. `DryRunWorkspace` logs the same messages as `FileWorkspace` without writing, so a use case does not branch on `--dry-run` to write or skip a file. Keep a `dry_run` flag in application code only for a decision that is not a write, and say why next to it. `Workspace.backup` takes the replacement content and skips the backup when the file already holds those bytes.
- Take the current time from `Clock` instead of calling `datetime.now()`.

## Composition root

`src/doomdeck/cli.py` is the only module that imports `argparse` or wires adapters together. For each command it parses arguments into typed requests and builds the adapters: `build_workspace` picks `DryRunWorkspace` for `--dry-run` and `FileWorkspace` otherwise, and `build_upstream_sources` builds `HttpDownloader` (through `build_downloader`), `GitHubReleaseSource`, and `ModDBPageSource`. It also builds `VdfSteamLibrary` and `SystemClock`. It passes those, `is_process_running` as `process_detector`, and `detect_steamos` as `steamos_detector` to the use cases, then prints the plan or report and chooses the exit code.

`cli.py` also decides how output looks. When stdout or stderr is an interactive terminal, `terminal_console` in `infrastructure/terminal.py` returns a rich `Console` for it: plans and reports go through `render_plan` and `render_validation_report`, log lines through `ConsoleLogHandler`, and `build_downloader` gives `HttpDownloader` a `TerminalDownloadProgress` bar. Otherwise it prints plain text. [ADR 0012](adr/0012-styled-output-only-on-a-terminal.md) records the rules.

## Enforced boundaries

`just architecture-check` runs `lint-imports`. It is part of `just check` and the `Static checks` CI job. The contracts are under `[tool.importlinter]` in [pyproject.toml](../pyproject.toml):

| Contract | Rule |
| --- | --- |
| Layers depend inward | Imports point inward: `cli` → `application` → `infrastructure` → `domain`. A lower layer never imports a higher one. |
| Domain performs no process, network, or filesystem-mutation I/O | `domain` does not import `http`, `os`, `shutil`, `socket`, `subprocess`, `tarfile`, `tempfile`, or `zipfile`. |
| Only the CLI adapter parses command-line arguments | `application`, `domain`, and `infrastructure` do not import `argparse`. |
| Application reaches Steam VDF files only through the SteamLibrary port | `application` does not import `binary_vdf`, `steam_compat`, `steam_input_vdf`, `steam_library`, or `steam_shortcuts`. |
| Application reaches GitHub, ModDB, and downloads only through source ports | `application` does not import `downloads`, `github_api`, `github_releases`, or `moddb`. |
| Only the CLI and infrastructure render to the terminal | `application` and `domain` do not import `rich`. |

Fix a broken contract by moving the code to the right layer. Do not add `ignore_imports` or narrow a layer list.

## Tests

- Test doubles replace ports and the injected detectors only. Pass them to the use case; do not patch application module attributes, and do not mock domain behavior.
- `tests/test_port_contracts.py` runs the same assertions against each port's test double and its real adapter, parametrized by `fake` and `real` (or `system`, `file`, and `recording-spy`). The network adapters run there with their HTTP functions (`_open_url`, `request_github_json`, `fetch_text_url`) replaced by offline doubles, so they never reach the network. A new port needs a contract test in this file.
- An autouse fixture in `tests/conftest.py` patches `doomdeck.cli.is_process_running` so CLI runs see no Doom Runner or Steam process, whatever runs on the host. Tests that need a running program pass `process_detector` to the use case, and tests marked `real_process_detection` keep the real detector.
- `tests/test_golden_files.py` runs the real use cases with `FakeClock` against a synthetic managed folder and compares the output with the files in `tests/golden/`. Goldens cover only bytes that another program reads. [CONTRIBUTING.md](../CONTRIBUTING.md#testing) describes the files and how to update them.
- BDD scenarios in `features/` and their steps in `tests/bdd/` run whole user workflows through `doomdeck.cli` on a temporary managed folder.
