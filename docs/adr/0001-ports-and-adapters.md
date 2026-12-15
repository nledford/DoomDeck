# 0001. Ports and adapters with layers enforced by import-linter

## Status

Accepted, 2026-12-15. PRs #33, #34, and #35.

## Context

Before these PRs, `cli.py` was about 1,160 lines and held most use cases. Application code passed preset manifests around as JSON dicts, read the time directly, imported the Steam VDF and network modules, and checked `dry_run` around each write. Tests replaced behavior by patching module attributes. Nothing stopped a rule from importing `subprocess` or a use case from parsing VDF.

## Decision

DoomDeck has four layers: `domain`, `application`, `infrastructure`, and `cli`. Imports point inward (`cli` → `application` → `infrastructure` → `domain`).

- #33 added the import-linter contracts and `just architecture-check`, moved pure rules into `domain/`, and replaced manifest dicts with `PresetManifest`.
- #34 moved the use cases out of `cli.py` into `application/` and forbade `argparse` outside `cli.py`.
- #35 added the `typing.Protocol` ports in `application/ports.py` (`Clock`, `Workspace`, `SteamLibrary`, `Downloader`, `ReleaseSource`, `ModDBSource`), made `cli.py` the composition root, and forbade `application` from importing the VDF and network modules.

[docs/architecture.md](../architecture.md) lists the layers, ports, adapters, and contracts.

## Consequences

- A boundary violation fails `just architecture-check`. The fix is to move the code, not to add an ignore.
- `--dry-run` is a choice of `Workspace` adapter, so use cases do not branch on it to write. #35 removed two dry-run writes this way: the Steam shortcut directory and refreshed mod metadata.
- `tests/fakes.py` holds a test double per port, and `tests/test_port_contracts.py` runs the same assertions on each double and its real adapter. A new port needs both.
- Helpers without a port (archives, hashing, hardware probes, `run_command`) are still imported by `application/` directly; the contracts allow it.
