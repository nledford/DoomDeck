# DoomDeck

[![Release](https://github.com/nledford/DoomDeck/actions/workflows/release.yml/badge.svg?branch=master)](https://github.com/nledford/DoomDeck/actions/workflows/release.yml)
[![Latest release](https://img.shields.io/github/v/release/nledford/DoomDeck)](https://github.com/nledford/DoomDeck/releases/latest)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fnledford%2FDoomDeck%2Fmaster%2Fpyproject.toml)](pyproject.toml)
[![License](https://img.shields.io/github/license/nledford/DoomDeck)](LICENSE)

Doom modding setup automation for Doom Runner, UZDoom, Brutal Doom, and Project Brutality on Steam Deck and other Linux PCs.

## What this tool does

`doomdeck` is a helper command for setting up Doom modding on a Steam Deck without manually wiring together engines, game files, launchers, and Steam shortcuts.

In plain terms, it:

- Creates a managed Doom folder, by default at `$HOME/Games/Doom` (`/home/deck/Games/Doom` on Steam Deck).
- Downloads and installs the Windows builds of Doom Runner and UZDoom.
- Finds supported Steam-installed Doom, Heretic, Hexen, and Strife game data, or imports owned game files from supplied directories.
- Looks for add-on WAD files from the Steam install and copies those too.
- Downloads or installs Brutal Doom.
- Downloads or installs Project Brutality.
- Creates ready-to-use Doom Runner presets.
- Creates exactly one Steam shortcut for Doom Runner, with all generated presets available inside Doom Runner.
- Writes UZDoom keyboard/mouse controls, graphics, quick save, and safe quick load settings, with hardware-aware graphics recommendations.
- Forces the generated Doom Runner shortcut to use Steam Proton by default. On Steam Deck, installs a DoomDeck Steam Input profile that maps Deck controls to keyboard and mouse input.
- Backs up files before replacing important generated files or modifying Steam shortcut/config files.

The tool is designed to be rerun. If you already ran it once, running it again updates the setup and reuses files that are already current.

## What it does not do

This repo does not include game files. Supply an owned, supported IWAD from Steam or another source. DoomDeck copies those files into the managed folder so Doom Runner and UZDoom can use them.

DoomDeck does not require root access. It works in your user folders.

## Requirements

- Steam Deck or Linux.
- Python 3.10 or newer.
- `uv` if you are running from a source checkout or installing with uv.
- At least one supported game IWAD that you are entitled to use.
- Internet access if you want DoomDeck to download Doom Runner, UZDoom, Brutal Doom, or Project Brutality.
- Access to `moddb.com` and its `dl.dbolical.com` download mirrors for ModDB downloads.

## Quick start

Install the `doomdeck` command from GitHub:

```bash
curl -LsSf https://raw.githubusercontent.com/nledford/DoomDeck/master/install.sh | sh
```

The installer downloads the GitHub source archive, creates an isolated Python environment under `~/.local/share/doomdeck/source/.venv`, installs DoomDeck's runtime Python dependencies there, and creates a `doomdeck` command in `~/.local/bin`. This only installs DoomDeck itself.

To see what an install would do without changing files:

```bash
doomdeck install --dry-run
```

Create or update the managed Doom setup:

```bash
doomdeck install
```

After it finishes, restart Steam. A single `Doom Runner` non-Steam game should appear. Launch Doom Runner from Steam, then choose a generated preset from Doom Runner's UI. Doom presets require a Doom IWAD; Brutal Doom and Project Brutality also require their mod files. Other supported games and expansions get separate presets when their required game files are present.

To check the setup later:

```bash
doomdeck validate
```

To update the `doomdeck` command itself later:

```bash
doomdeck self-update
```

## Other ways to run DoomDeck

Run it directly from GitHub with uv, without installing it:

```bash
uvx --from git+https://github.com/nledford/DoomDeck.git doomdeck install
```

From a checkout of this repository, run commands through uv:

```bash
uv run doomdeck --help
uv run doomdeck install
```

The old script path still works from a checkout for compatibility:

```bash
python3 doom_deck_setup.py install
```

DoomDeck is not published to PyPI yet. Once it is, `uvx doomdeck install` and `uv tool install doomdeck` will also work.

## Other Doom-engine games

DoomDeck looks for Heretic, Hexen, and Strife in supported Steam installs as well as Doom. To import game files from another source, pass an owned game data directory; repeat the option for multiple directories:

```bash
doomdeck install --game-dir /path/to/game-files
```

Supported filenames include `HERETIC.WAD`, `HEXEN.WAD`, `STRIFE1.WAD`, `CHEX.WAD`, `CHEX3.WAD`, `FREEDOOM1.WAD`, `FREEDOOM2.WAD`, and `FREEDM.WAD`. [Freedoom](https://freedoom.github.io/download.html) supplies its own free game data; extract it and pass its directory with `--game-dir`. FreeDM is intended for multiplayer.

Hexen: Deathkings requires both `HEXEN.WAD` and `HEXDD.WAD`; Strife: Veteran Edition requires both `STRIFE1.WAD` and `SVE.WAD`. DoomDeck creates expansion presets only when their base games are also present. For Strife's spoken dialogue, provide `VOICES.WAD` alongside the Strife game files. DoomDeck does not download game data. Doom gameplay mods are not automatically attached to non-Doom presets; individual mods may require assets from the original Doom games.

The Deck profile's left-trackpad radial menu exposes game-specific controls using the existing utility keys. In Heretic and Hexen, `Q`/`F`/`G` are inventory previous/use/next, and `U`/`Left Alt`/`L` are fly up/down/land. In Strife, `Q`/`F`/`G` are inventory previous/use/next and `U`/`Left Alt`/`L` show objectives, keys, and stats. Chex uses Doom-style controls.

## Device defaults

By default, `install` identifies known Steam Deck and handheld models from Linux DMI manufacturer and product information. Unknown or unavailable hardware information uses neutral defaults; DoomDeck does not assume that an unknown device is a Deck. The install plan and `validate` report show the selected profile and its evidence.

- **Steam Deck:** Deck Steam Input layout and a recommended Deck graphics preset.
- **Other handhelds, desktops, and unknown devices:** no Deck-specific Steam Input layout; configure other controllers in Steam.

Override detection with `doomdeck install --device deck`, `--device handheld`, or `--device desktop`; use `--device auto` to detect again. The selected device profile is stored under the managed folder and used by `validate`. Switching away from Deck defaults does not remove previously deployed Steam Input profiles; remove or change them in Steam if no longer wanted.

## Graphics and display

On a first install, DoomDeck observes active displays and Vulkan-visible GPUs when optional system tools are available. It recommends **Deck**, **Balanced**, or **High**, and records the evidence in the install plan. GPU enumeration does not establish which GPU Steam/Proton will use. Unknown or multiple physical GPUs use a conservative recommendation. Display detection is best-effort: X11 uses `xrandr`; Wayland uses `wlr-randr` or KDE's `kscreen-doctor`, when available.

Graphics recommendations are independent of `--device`. New installs use the recommendation, with resolution left to the game unless explicitly selected. Deck defaults cap FPS at 60; Balanced and High do not impose a cap. Existing installations keep their graphics settings when upgraded; ordinary reinstalls preserve the UZDoom INI and Doom Runner video options. Saved selections appear in `validate`, but user edits may make the effective settings different.

```bash
doomdeck install --graphics-preset high
doomdeck install --resolution 3440x1440 --fps 100
doomdeck install --resolution native --fps uncapped
doomdeck install --monitor-index 1
doomdeck install --redetect-graphics
doomdeck install --reapply-graphics
```

`--redetect-graphics` refreshes the observation and recommendation without applying them. `--graphics-preset auto` detects again and applies the recommendation. `--reapply-graphics` deliberately reapplies the saved preset and overrides; altered files are backed up. Use `custom` to retain unspecified settings. Resolution or FPS flags change only those settings. `--monitor-index` is the Doom Runner monitor dropdown index: 0 means default, and 1 is its first monitor. Linux connector names or their listed order do **not** establish the monitor order seen by Proton; check Doom Runner before selecting an index.

DoomDeck migrates its unchanged legacy video commands out of generated autoexec files so they do not override UZDoom settings on every launch. User-modified commands remain, and can still override INI settings; inspect the autoexec if an explicit setting does not take effect.

## Managed folder layout

By default, DoomDeck manages this folder:

```text
$HOME/Games/Doom/
```

On Steam Deck, this normally resolves to:

```text
/home/deck/Games/Doom/
```

Important subfolders include:

- `tools/doomrunner/` - Windows Doom Runner executable and primary generated `options.json`.
- `source-ports/uzdoom/` - Windows UZDoom executable.
- `iwads/` - Main Doom game data files copied from Steam.
- `pwads/` - Add-on WAD files copied from Steam.
- `mods/brutal-doom/` - Brutal Doom files and metadata.
- `mods/project-brutality/` - Project Brutality files and metadata.
- `configs/doomrunner/` - Generated Doom Runner manifest and policy files.
- `configs/uzdoom/` - Generated UZDoom configs.
- `launchers/` - Helper scripts for generated presets. These are not added to Steam.
- `saves/` - Save-game folders used by presets.
- `screenshots/` - Screenshot folders used by presets.
- `downloads/` - Downloaded upstream files.
- `backups/` - Backups made before replacements.
- `logs/` - Script log files. `validate`, `backup`, `clean`, and `restore` write no log file when the managed folder does not exist, so they do not create it.
- `docs/` - Extra generated setup notes.

## Commands

Run `doomdeck <command> [options]` (`uv run doomdeck` from a source checkout). The [command reference](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#commands) lists every option.

- [`install`](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#install-options): Creates or updates the full DoomDeck setup.
- [`install-wads`](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#install-wads-options): Downloads ModDB WAD archives into the managed `pwads/` folder, then refreshes the content groups in Doom Runner's `options.json` copies (including the one in the Doom Runner shortcut's Proton prefix) and the setup guide.
- [`validate`](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#validate-options): Checks whether the setup looks complete and prints a pass/warn/fail report.
- [`backup`](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#backup-options): Creates a `.tar.gz` backup of the managed Doom folder.
- [`clean`](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#clean-options): Moves or deletes the managed Doom folder safely.
- [`restore`](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#restore-options): Restores a backup archive.
- [`self-update`](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#self-update-options): Updates the DoomDeck command installed by `install.sh`.

Options shared by several commands are in [Common options](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#common-options).

In an interactive terminal, DoomDeck colors its plans, the validation report, and log levels, and shows a progress bar during downloads. Piped output and log files stay plain text; [Terminal output](https://github.com/nledford/DoomDeck/blob/master/docs/cli.md#terminal-output) explains this and how `NO_COLOR` turns color off.

## Steam notes

DoomDeck tries to find Steam automatically in common Steam Deck and Linux locations. It looks for:

- Steam library folders.
- Supported Steam game installations, including `DOOM + DOOM II`, Heretic, Hexen, and Strife.
- Your Steam userdata folder.
- `shortcuts.vdf`, where non-Steam game shortcuts are stored.
- `localconfig.vdf`, where Steam stores per-shortcut compatibility tool mappings.

If detection fails, pass `--steam-root` or `--steam-user-id`.

If Steam is running, DoomDeck normally refuses to edit Steam shortcut and compatibility files because Steam may overwrite changes. Close Steam first, use `--shutdown-steam`, or use `--skip-steam-shortcut`.

If Doom Runner is running, `install` stops before changing anything whenever it would download Doom Runner or rewrite Doom Runner's `options.json` copies, because Doom Runner rewrites `options.json` on exit. Close Doom Runner first. An install with both `--skip-downloads` and `--skip-doomrunner-live-config` (and no `--doomrunner-asset-url`) can run while Doom Runner is open.

After adding or updating the Steam shortcut, restart Steam before expecting `Doom Runner` to appear in Gaming Mode.

Windows Doom Runner stores its data beside `DoomRunner.exe` when that directory is writable. DoomDeck installs Doom Runner into your user-managed Doom folder, so it writes the primary generated Doom Runner configuration to:

```text
$HOME/Games/Doom/tools/doomrunner/options.json
```

DoomDeck also writes compatibility mirror copies under the managed config folders and the generated Steam shortcut's Proton prefix.

## Mod notes

### Brutal Doom

By default, DoomDeck checks ModDB and installs Brutal Doom as:

```text
mods/brutal-doom/brutal-doom.pk3
```

Use `--brutal-doom-channel stable` if you prefer non-beta candidates. Use `--brutal-doom-file` if you already downloaded a file yourself.

### Project Brutality

By default, DoomDeck checks GitHub and installs Project Brutality as:

```text
mods/project-brutality/project-brutality.pk3
```

Use `--project-brutality-file` if you already downloaded a file yourself.

### ModDB WAD archives

Use `doomdeck install-wads` with one or more ModDB add-on or file page URLs to download map archives and extract playable `.wad` or `.pk3` files into:

```text
pwads/
```

`install-wads` is the targeted command for adding WADs after the base setup is complete. DoomDeck does not create a preset for these downloads. Doom Runner already points its map directory at `pwads/`, so the extracted WAD can be selected inside an existing preset.

Rerunning the full installer preserves existing custom PWADs. If a Steam add-on WAD has the same destination name as a file already in `pwads/`, DoomDeck leaves the existing file in place.

### Automatic content groups

DoomDeck builds Doom Runner-style group metadata for presets, map packs, and mods. The generated group data is written to:

```text
configs/doomrunner/preset-manifest.json
configs/doomrunner/content-groups.json
```

Full installs also include the same metadata in Doom Runner's generated `options.json` copies. Running `install-wads` refreshes `content-groups.json` and, when they are present, updates the existing preset manifest, the managed folder's `docs/DOOM_RUNNER_SETUP.md`, and the generated `options.json` copies. Those copies include the one in the Doom Runner Steam shortcut's Proton prefix; `install-wads` finds it with the same Steam detection as `install` (or `--steam-root` and `--steam-user-id`) and does not change Steam shortcuts. It stops before changing anything if Doom Runner is running while that Proton-prefix copy exists, because Doom Runner rewrites it on exit.

Grouping is automatic. DoomDeck prefers explicit metadata such as managed mod metadata and preset categories, then directory/package names, then conservative filename heuristics. Current groups include Brutal Doom forks, weapon mods, total conversions, Master Levels, map packs, mutators, textures, visors, music, and Other.

Custom WADs can also have friendly display names without changing the actual WAD filename or path. DoomDeck resolves PWAD display names from optional user overrides, manifest metadata, a small curated list of well-known filenames such as `DTWID.wad`, and finally a conservative cleanup of separator-heavy filenames. The original path remains the selectable/launchable value.

To override a WAD label, create `configs/doomrunner/wad-display-names.json`:

```json
{
  "schema": "doom-deck-setup/wad-display-names/v1",
  "display_names": {
    "DTWID.wad": "Doom The Way ID Did",
    "pwads/custom-map.wad": "My Custom Map"
  }
}
```

Keys may be a filename, a path relative to the managed root, a path relative to `pwads/`, or an absolute path. Values are display labels only; DoomDeck does not rename, move, or replace WAD files.

Group headers are metadata only. They are not written as selectable WADs, mods, map packs, or launchable presets, so existing launch paths and preset references remain valid.

## Safety boundaries

DoomDeck downloads executable tools and mod archives only over HTTPS. For automatically discovered GitHub and ModDB downloads, DoomDeck also restricts the initial download host to the expected upstream service and verifies available size or checksum metadata before installing the payload.

Explicit `--brutal-doom-url`, `--project-brutality-url`, `--doomrunner-asset-url`, and `--uzdoom-asset-url` values are still accepted, but they must use HTTPS. Prefer local file options when you need to install an artifact from another source you already inspected.

Restore archives are intentionally strict. `doomdeck restore` only restores regular files and directories whose archive paths stay under the selected managed root parent and start with the selected managed root folder name. It rejects absolute paths, path traversal, links, special file entries, and archives with an unexpected top-level folder even if an older archive extractor would have accepted them.

## Troubleshooting

Run validation first:

```bash
doomdeck validate
```

Run with more detail:

```bash
doomdeck validate --verbose
```

If downloads fail, rerun later or manually download the mod and pass `--brutal-doom-file` or `--project-brutality-file`.

If Steam shortcut creation fails, close Steam and rerun:

```bash
doomdeck install --shutdown-steam
```

If you do not want DoomDeck touching Steam shortcuts:

```bash
doomdeck install --skip-steam-shortcut
```

If Doom Runner already has settings you want to keep untouched:

```bash
doomdeck install --skip-doomrunner-live-config
```

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, project layout, checks, commit conventions, and the release process.

## Legal note

You need to provide your own legally owned Doom game files. DoomDeck only copies files from your Steam installation and installs community tools or mods from their upstream locations.
