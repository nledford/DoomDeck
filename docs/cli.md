# DoomDeck command reference

This page lists every DoomDeck command and its options; see the [README](../README.md) for setup and background.

## Commands

DoomDeck uses subcommands:

```bash
doomdeck <command> [options]
```

When running from a source checkout, use `uv run doomdeck` in place of `doomdeck`.

Available commands:

| Command | What it does | When to use it |
| --- | --- | --- |
| `install` | Creates or updates the full DoomDeck setup. | Use this first. Rerun it when you want to update downloaded tools, mods, configs, or Steam launch metadata. |
| `install-wads` | Downloads ModDB WAD archives into the managed `pwads/` folder, then refreshes the content groups in Doom Runner's `options.json` copies (including the one in the Doom Runner shortcut's Proton prefix) and the setup guide. | Use this after the base install when you want to add or update map WADs without running the full installer. |
| `validate` | Checks whether the setup looks complete and prints a pass/warn/fail report. | Use this after install, after moving files, or when something does not launch correctly. |
| `backup` | Creates a `.tar.gz` backup of the managed Doom folder. | Use this before large manual changes or before experimenting. |
| `clean` | Moves or deletes the managed Doom folder safely. | Use this when you want to remove the generated setup and start over. |
| `restore` | Restores a backup archive. | Use this to roll back to a previous backed-up managed folder. |
| `self-update` | Updates the DoomDeck command installed by `install.sh`. | Use this when you want the latest DoomDeck application code without rerunning the shell installer. |

## Terminal output

When stdout or stderr is an interactive terminal, DoomDeck colors the plan headings, each `[PASS]`, `[WARN]`, and `[FAIL]` in the validation report, and the level of each log line, and shows a progress bar during downloads. The words are the same as in plain output.

- Set `NO_COLOR=1` to turn off color. Bold and dim text stay.
- When the output goes to a pipe or a file, or `TERM` is `dumb`, DoomDeck prints plain text with no styling and no progress bar.
- Log files under the managed folder's `logs/` are always plain text.

## Common options

These options work with the managed Doom setup commands: `install`, `install-wads`, `validate`, `backup`, `clean`, and `restore`.

| Option | What it means | When to use it |
| --- | --- | --- |
| `-h`, `--help` | Shows help for the selected command. | Use this when you want a quick reminder in the terminal. |
| `--root ROOT` | Changes the managed Doom folder. Default: `$HOME/Games/Doom`. | Use this if you want everything stored somewhere else, such as an SD card. |
| `--steam-root STEAM_ROOT` | Tells DoomDeck exactly where your Steam folder is. | Use this if Steam is installed in a non-standard place or auto-detection fails. |
| `--steam-user-id STEAM_USER_ID` | Tells DoomDeck which Steam userdata ID to use. | Use this if the wrong Steam profile is detected or you have multiple Steam users. |
| `--dry-run` | Prints planned actions and logs intent without writing files. | Use this before a first run if you want to preview changes. |
| `--verbose` | Shows more detailed debug logging in the terminal. | Use this when troubleshooting. |

Example with a custom root:

```bash
doomdeck install --root /run/media/mmcblk0p1/Games/Doom
```

## `install` options

Basic install:

```bash
doomdeck install
```

The `install` command creates the folder layout, installs Windows Doom tools, copies Doom files from Steam, writes configs, creates presets, installs mods, and adds one Doom Runner Steam shortcut that runs through Proton.

| Option | What it means | When to use it |
| --- | --- | --- |
| `--device {auto,deck,handheld,desktop}` | Chooses the device defaults; `auto` detects known hardware. | Override detection when using a dock, a controller, or unsupported hardware. |
| `--graphics-preset {auto,deck,balanced,high,custom}` | Chooses and applies graphics defaults. | Select `auto` to apply a fresh recommendation, or `custom` to keep unspecified settings. |
| `--resolution VALUE` | Sets `WIDTHxHEIGHT` or `native` to leave resolution to the game. | Use `native` when moving between monitors. |
| `--fps VALUE` | Sets an FPS cap or `uncapped` to disable it. | Override a preset's cap. |
| `--monitor-index N` | Selects a Doom Runner monitor dropdown index; 0 uses its default. | Set this after checking the monitor order in Doom Runner. |
| `--redetect-graphics` | Refreshes detected hardware and the recommendation without applying it. | Use after changing displays or GPUs. |
| `--reapply-graphics` | Reapplies the saved graphics preset and overrides. | Reset selected graphics settings deliberately. |
| `--game-dir PATH` | Imports supported game files from a directory; repeat for multiple directories. | Use for non-Steam installations, Chex Quest, or Freedoom. |
| `--skip-downloads` | Does not download Windows tools or managed mod archives. It only reuses files already present. | Use this when offline, or when you already placed files in the managed folder and do not want network access. |
| `--force-download` | Downloads release assets and managed mod archives again, even if files already exist in `downloads/`. | Use this to refresh corrupted downloads or force an update check to replace cached files. |
| `--doomrunner-asset-url URL` | Uses a specific Doom Runner Windows ZIP URL instead of auto-selecting the latest GitHub release asset. | Use this if auto-selection picks the wrong file or you want a specific build. |
| `--uzdoom-asset-url URL` | Uses a specific UZDoom Windows ZIP URL instead of auto-selecting the latest GitHub release asset. | Use this if you need a specific UZDoom build. |
| `--brutal-doom-url URL` | Downloads Brutal Doom from a specific `.pk3` or `.zip` URL. | Use this if ModDB auto-discovery fails or you want a known exact file. |
| `--project-brutality-url URL` | Downloads Project Brutality from a specific `.pk3` or `.zip` URL. | Use this if GitHub auto-selection is not what you want. |
| `--prefer-legacy-appimage` | Deprecated compatibility flag. Windows ZIP assets are now used. | You usually do not need this. |
| `--proton-compat-tool TOOL` | Sets the Steam compatibility tool for the generated Doom Runner shortcut. Default: `proton_10`. | Use this to try another Steam tool such as `proton_experimental` if the default has a compatibility issue. |
| `--brutal-doom-channel latest` | Lets DoomDeck pick the newest Brutal Doom candidate it can find, including beta or test builds. This is the default. | Use this if you want the newest available Brutal Doom build. |
| `--brutal-doom-channel stable` | Prefers non-beta Brutal Doom candidates. | Use this if you prefer a less experimental Brutal Doom version. |
| `--brutal-doom-file PATH` | Installs Brutal Doom from a local `.pk3`, `.wad`, or `.zip` file. | Use this if you downloaded Brutal Doom manually in a browser. |
| `--project-brutality-file PATH` | Installs Project Brutality from a local `.pk3`, `.wad`, or `.zip` file. | Use this if you downloaded Project Brutality manually. |
| `--skip-brutal-doom` | Does not download, update, or install Brutal Doom. If an existing managed Brutal Doom file exists, it can still be used; otherwise the Brutal Doom preset is omitted. | Use this if you only want vanilla UZDoom or Project Brutality. |
| `--skip-project-brutality` | Does not download or install Project Brutality. If an existing managed Project Brutality file exists, it can still be used; otherwise the Project Brutality preset is omitted. | Use this if you only want vanilla UZDoom or Brutal Doom. |
| `--skip-steam-shortcut` | Does not edit Steam's `shortcuts.vdf` or Proton compatibility mapping. | Use this if you do not want DoomDeck to add Doom Runner to Steam. |
| `--skip-doomrunner-live-config` | Does not write Doom Runner's generated `options.json` copies. | Use this if you already customized Doom Runner and do not want DoomDeck to overwrite generated settings. Existing options are backed up when rewritten, but this avoids touching the portable Doom Runner options file and compatibility mirrors. |
| `--shutdown-steam` | Attempts to shut down Steam before editing `shortcuts.vdf` and `localconfig.vdf`. | Use this if Steam is running and you want the script to close it before adding or updating shortcuts. |
| `--allow-steam-running` | Allows Steam config modification even if Steam appears to be running. | Use this only if you understand the risk. Steam can overwrite shortcut or compatibility changes while it is open. |
| `--experimental-doomrunner-config` | Deprecated compatibility flag. Doom Runner generated options are now written by default. | You usually do not need this. It only records that the old flag was requested. |

Examples:

```bash
doomdeck install --brutal-doom-channel stable
```

```bash
doomdeck install --brutal-doom-file ~/Downloads/brutal-doom.pk3
```

```bash
doomdeck install --project-brutality-file ~/Downloads/Project_Brutality.pk3
```

```bash
doomdeck install --skip-steam-shortcut
```

```bash
doomdeck install --shutdown-steam
```

## `install-wads` options

Install or update ModDB WAD archives without running the full install workflow:

```bash
doomdeck install-wads https://www.moddb.com/games/doom/addons/doom-the-way-id-did-v11
```

| Argument or option | What it means | When to use it |
| --- | --- | --- |
| `moddb_url` | ModDB add-on or file page URL to download and extract `.wad` or `.pk3` map payloads into `pwads/`. Pass multiple URLs to install multiple archives. | Use this when you want to add WADs after the base DoomDeck install. |
| `--force-download` | Downloads WAD archives again, even if files already exist in `downloads/`. | Use this to refresh a cached archive or force an update from ModDB. |

With `--dry-run`, `install-wads` lists the archives it would download and install without downloading them, so it cannot list the WAD files inside an archive that is not already in `downloads/`.

## `self-update` options

Basic self-update:

```bash
doomdeck self-update
```

`self-update` updates DoomDeck's own source-archive install, normally at `~/.local/share/doomdeck/source`. It downloads the GitHub source archive, extracts it to a temporary directory, creates a fresh isolated Python environment with DoomDeck's runtime dependencies, runs an import smoke test, and then swaps the managed DoomDeck source directory with rollback support.

It does not change the managed Doom folder, Doom Runner, UZDoom, WADs, mods, presets, saves, or Steam shortcuts. After updating DoomDeck itself, run `doomdeck install` when you want the new application code to refresh the game setup.

If you are running from a Git checkout, use `git pull` instead. `self-update` intentionally refuses to replace checkout directories.

| Option | What it means | When to use it |
| --- | --- | --- |
| `--check` | Prints the current DoomDeck version, source path, and update archive without downloading. | Use this to confirm what would be updated. |
| `--dry-run` | Prints the planned self-update actions without downloading or writing files. | Use this before updating if you want to inspect the target paths. |
| `--verbose` | Shows more detailed debug logging in the terminal. | Use this when troubleshooting the update. |
| `--repo-url URL` | Builds the default source archive URL from a different GitHub repository URL. | Use this only when testing a fork. |
| `--ref REF` | Builds the default source archive URL from a different branch name. Default: `master`. | Use this to update from another branch. |
| `--archive-url URL` | Downloads a specific DoomDeck source `.tar.gz` archive. | Use this for a known archive URL or non-branch archive. |
| `--install-dir PATH` | Overrides the DoomDeck source install directory. | Use this only for a custom `install.sh` install location or testing. |

## `validate` options

Basic validation:

```bash
doomdeck validate
```

`validate` checks for the generated folder layout, Windows Doom Runner and UZDoom executables, IWADs, add-on WADs, mod aliases, preset manifest, Doom Runner options, launchable preset paths, UZDoom configs, shell script syntax, Steam detection, the single generated Doom Runner Steam shortcut, Proton compatibility mapping, and backups.

It prints results as:

- `PASS` - This part looks good.
- `WARN` - This may be okay, but you should read the message.
- `FAIL` - Something required is missing or broken.

Use the common options with `validate` when needed:

```bash
doomdeck validate --verbose
```

```bash
doomdeck validate --root /path/to/Doom
```

## `backup` options

Basic backup:

```bash
doomdeck backup
```

`backup` creates a compressed `.tar.gz` archive in the managed folder's `backups/` directory. It excludes nested backup archives so backups do not recursively contain older backups.

Use it before manual edits or before trying a different set of mods:

```bash
doomdeck backup
```

Preview without writing:

```bash
doomdeck backup --dry-run
```

## `clean` options

Basic clean:

```bash
doomdeck clean
```

By default, `clean` does not delete the managed Doom folder. It moves it aside to a timestamped folder such as:

```text
$HOME/Games/Doom.removed-YYYYMMDD-HHMMSS
```

This is useful when you want to start over but still keep the old files nearby.

| Option | What it means | When to use it |
| --- | --- | --- |
| `--yes-delete` | Creates an external backup archive, then permanently deletes the managed root folder. | Use this only when you really want the managed folder removed instead of moved aside. |

Preview clean actions:

```bash
doomdeck clean --dry-run
```

Delete after making an external backup archive:

```bash
doomdeck clean --yes-delete
```

## `restore` options

Basic restore:

```bash
doomdeck restore /path/to/backup.tar.gz
```

`restore` extracts a backup archive under the managed folder's parent directory. The archive must contain the selected managed root folder name, such as `Doom/`, at its top level. If the managed folder already exists, DoomDeck validates the archive first, then moves the current folder aside using a timestamped name like:

```text
$HOME/Games/Doom.pre-restore-YYYYMMDD-HHMMSS
```

| Argument | What it means | When to use it |
| --- | --- | --- |
| `backup_archive` | Path to a `.tar.gz` backup archive. | Use this to choose which saved backup to restore. |

Preview a restore:

```bash
doomdeck restore /path/to/backup.tar.gz --dry-run
```
