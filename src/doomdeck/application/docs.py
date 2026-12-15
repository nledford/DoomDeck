"""Generate DoomDeck user-facing setup documentation."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from doomdeck.application.doomrunner import doomrunner_options_paths
from doomdeck.application.ports import Workspace
from doomdeck.domain.graphics import GraphicsSettings
from doomdeck.domain.models import Dirs
from doomdeck.domain.mods import PROJECT_BRUTALITY_MOD
from doomdeck.domain.presets import PresetManifest
from doomdeck.domain.proton import proton_windows_path


def render_content_group_guide(manifest: PresetManifest) -> str:
    content_groups = manifest.content_groups
    if content_groups is None:
        return ""
    section_titles = {
        "presets": "Preset Groups",
        "map_packs": "Map Pack Groups",
        "mods": "Mod Groups",
    }
    output = "\n## Automatic Content Groups\n\nDoomDeck writes group metadata separately from launchable items. Group headings are labels only; the entries listed under them remain the selectable presets, WADs, map packs, and mods.\n"
    wrote_any = False
    for section_key, title in section_titles.items():
        groups = content_groups.get(section_key, [])
        if not isinstance(groups, list) or not groups:
            continue
        wrote_any = True
        output += f"\n### {title}\n"
        for group in groups:
            if not isinstance(group, dict):
                continue
            group_data = cast(Mapping[str, object], group)
            output += f"\n#### {group_data.get('display_name', group_data.get('id', 'Group'))}\n"
            items = group_data.get("items", [])
            if not isinstance(items, list):
                continue
            for raw_item in items:
                if not isinstance(raw_item, dict):
                    continue
                item = cast(Mapping[str, object], raw_item)
                path = f" - `{item['path']}`" if item.get("path") else ""
                output += f"- `{item.get('display_name', item.get('id', 'item'))}`{path}\n"
    return output if wrote_any else ""


def write_doomrunner_setup_guide(dirs: Dirs, manifest: PresetManifest, workspace: Workspace) -> None:
    live_options_primary = doomrunner_options_paths(dirs)[0]
    doomrunner_guide = f"""# Doom Runner Setup Guide

DoomDeck installs the Windows builds of Doom Runner and UZDoom, copies supported owned IWADs, creates one Doom Runner Steam shortcut that runs through Proton, writes Doom Runner's generated options file beside `DoomRunner.exe`, and writes a stable preset manifest:

`{live_options_primary}`

`{dirs.doomrunner_config / 'preset-manifest.json'}`

DoomDeck also writes a Doom Runner options copy into the generated Steam shortcut's Proton prefix when Steam shortcut creation is enabled. The portable options file beside `DoomRunner.exe` is the primary file for DoomDeck's user-writable Windows install; the Proton prefix copy covers Doom Runner's fallback `%AppData%` behavior. All generated presets are launched from inside Doom Runner.

Doom Runner should open through Steam/Proton with the generated UZDoom engine, IWADs, and presets already listed. Existing generated Doom Runner options are backed up under:

`{dirs.backups}`

## Initial Doom Runner check

1. Launch `Doom Runner` from Steam Gaming Mode.

2. Confirm this engine exists:

   - Engine name: `UZDoom`
   - Executable path: `{proton_windows_path(dirs.uzdoom / 'uzdoom.exe')}`
   - Engine family: `UZDoom` if shown, otherwise `ZDoom` / `GZDoom-family`
   - Config directory: `{proton_windows_path(dirs.uzdoom_config)}`
   - Data directory: `{proton_windows_path(dirs.root)}`

3. Confirm IWADs are listed from:

   `{dirs.iwads}`

4. Confirm the map directory is:

   `{dirs.pwads}`

   ModDB WAD archives installed with `doomdeck install-wads` are extracted here so they can be selected inside a preset.

5. Confirm these presets are listed:

"""
    for preset in manifest.presets:
        files = ", ".join(str(file_path) for file_path in preset.files) or "none"
        doomrunner_guide += f"- `{preset.name}`\n  - IWAD: `{preset.iwad}`\n  - Config: `{preset.config}`\n  - Autoexec: `{preset.autoexec}`\n  - Files/mods: `{files}`\n"
    doomrunner_guide += render_content_group_guide(manifest)
    doomrunner_guide += """
## Preset launchers

DoomDeck creates helper scripts in `launchers/` for each preset. These scripts are not added to Steam. Open the single `Doom Runner` Steam shortcut and choose a generated preset there so Windows UZDoom runs through Proton with Steam Input.
"""
    workspace.write_text(dirs.docs / "DOOM_RUNNER_SETUP.md", doomrunner_guide)


def write_docs(
    dirs: Dirs,
    manifest: PresetManifest,
    brutal_path: Path | None,
    project_brutality_path: Path | None,
    workspace: Workspace,
    logger: logging.Logger,
    *,
    appid: str,
    brutal_doom_source_url: str,
    project_brutality_repo: str,
    deck: bool = True,
    graphics: GraphicsSettings | None = None,
) -> None:
    # Generated Markdown, not a SQL expression.
    layout = (  # nosec B608
        f"""# Doom Deck Setup Layout

Generated by `doomdeck`.

```text
{dirs.root}/
├── tools/doomrunner/              Windows Doom Runner executable for Proton
├── source-ports/uzdoom/           Windows UZDoom executable for Proton
├── iwads/                         Legal IWAD copies from Steam app {appid}
├── pwads/                         User PWADs and map packs
├── mods/brutal-doom/              Managed Brutal Doom .pk3 and update metadata
├── mods/project-brutality/         Downloaded Project Brutality .pk3
├── configs/doomrunner/            Generated manifest and Doom Runner setup guide
├── configs/uzdoom/                Doom, mod, and other game control profiles
├── configs/steam-input/           Steam Deck Steam Input profile when enabled
├── launchers/                     Generated preset helper scripts and launch metadata
├── saves/                         Save-game location for future use
├── screenshots/                   Screenshot location for future use
├── downloads/                     Downloaded upstream release assets
├── backups/                       Backups made before replacement/modification
└── logs/                          Script logs
```
"""
    )
    profile_description = (
        "On Steam Deck, DoomDeck generates and deploys the Steam Deck profile described below."
        if deck else
        "This installation does not deploy a Steam Deck profile. Configure your controller in Steam Input if needed."
    )
    if graphics is None:
        display_description = "the selected device's defaults"
    else:
        resolution = f"{graphics.width}x{graphics.height}" if graphics.width is not None else "game default"
        fps = "uncapped" if graphics.fps == 0 else str(graphics.fps) if graphics.fps is not None else "preset default"
        display_description = f"the saved {graphics.preset} preset, resolution {resolution}, FPS {fps}, and Doom Runner monitor index {graphics.monitor}"
    steam_input = f"""# Steam Input Profiles for Doom Runner / UZDoom

DoomDeck installs the Windows builds of Doom Runner and UZDoom and forces the generated Doom Runner Steam shortcut to use the configured Steam compatibility tool. The default is `proton_10`.

{profile_description}

When enabled, the managed Steam Deck Steam Input profile is stored at:

`{dirs.steam_input_config / 'doomrunner' / 'controller_neptune.vdf'}`

When enabled and the Doom Runner shortcut is written, DoomDeck deploys the same profile into Steam's `Steam Controller Configs/<steam-user-id>/config/doom runner/controller_neptune.vdf` location and registers it in `configset_controller_neptune.vdf` when a Steam user is known.

The profile is named `DoomDeck Hybrid KB/M`. It emits keyboard and mouse input, not gamepad input, so the generated UZDoom profiles control exactly what the keys mean. Gyro is intentionally unbound/disabled.

The saved graphics selection is {display_description}. Existing user-edited settings may differ.

## Selected Steam Deck layout

- Left stick: WASD movement; L3 toggles UZDoom `cl_run` on/off.
- Right trackpad: primary mouse aiming, sensitivity 50.
- Right stick: conservative mouse aiming backup, sensitivity 35.
- Right trigger: Mouse1 fire.
- Left trigger: Mouse2 alt-fire / aim down sights.
- Left/right bumpers: previous/next weapon by mouse wheel.
- A: `E` use and menu select.
- B: `Left Ctrl` crouch and menu back in UZDoom profiles that support crouch.
- X: `R` reload.
- Y and L4: `Space` jump, or use in the classic profile.
- R4: `Left Ctrl` crouch without leaving aim.
- L5: `F6` quick save.
- R5: long-press `F9` quick load. No normal combat press emits quick load.
- D-pad: arrow keys for menu navigation.
- Menu/Start: `Escape` menu/pause.
- View/Select: `Tab` automap.
- Left trackpad radial: direct weapon slots `1`-`9`/`0`, plus Brutal Doom / Project Brutality utility keys `Q`, `F`, `G`, `U`, `Left Alt`, and `L`.

## Profile behavior

- `configs/uzdoom/classic/autoexec.cfg`: classic Doom feel, no freelook, no jump, no crouch, Always Run enabled.
- `configs/uzdoom/modern/autoexec.cfg`: UZDoom keyboard/mouse FPS controls with freelook, jump, crouch, reload, alt-fire, quick save/load, and weapon slots.
- `configs/uzdoom/brutal/autoexec.cfg`: modern controls while preserving `Q` for Brutal Doom's default kick binding.
- `configs/uzdoom/project-brutality/autoexec.cfg`: modern controls while preserving Project Brutality KEYCONF defaults for `Q`, `F`, `G`, `U`, `Left Alt`, and `L`.
- Heretic and Hexen profiles: `Q`/`F`/`G` select and use inventory; `U`/`Left Alt`/`L` fly up/down/land.
- Strife profile: `Q`/`F`/`G` select and use inventory; `U`/`Left Alt`/`L` show objectives, keys, and stats.
- Chex Quest and Freedoom profiles: Doom-style controls. Deathkings and Strife: Veteran Edition use their base games' controls.

These keys are on the left-trackpad radial menu in the Deck layout. Each game's profile interprets them independently; Doom mod bindings are unchanged.

For mods with a verified flashlight key, use the left-trackpad radial `F` key. Stock UZDoom/GZDoom-family configs use `F` as zoom where no first-party flashlight binding was found.
"""
    brutal = f"""# Brutal Doom

Brutal Doom is checked from the official ModDB project/download pages when you rerun:

```bash
doomdeck install
```

The default update channel is `latest`, which can include beta/test builds such as v22 test releases. To prefer the newest non-beta candidate DoomDeck can identify, use:

```bash
doomdeck install --brutal-doom-channel stable
```

Managed file:

`{brutal_path or 'not found yet'}`

Metadata:

`{dirs.brutal / 'brutal-doom.json'}`

To use a specific browser-downloaded file instead:

```bash
doomdeck install --brutal-doom-file /path/to/brutal-doom.pk3
```

To skip Brutal Doom update checks:

```bash
doomdeck install --skip-brutal-doom
```

Source project:

`{brutal_doom_source_url}`
"""
    project_brutality = f"""# Project Brutality

Project Brutality is checked from GitHub and installed as a root-normalized `.pk3` for UZDoom/Doom Runner.

Managed file:

`{project_brutality_path or (dirs.project_brutality / PROJECT_BRUTALITY_MOD.alias)}`

To update it, rerun:

```bash
doomdeck install
```

To use a manually downloaded file instead:

```bash
doomdeck install --project-brutality-file /path/to/Project_Brutality.pk3
```

Source repository:

`https://github.com/{project_brutality_repo}`
"""
    workspace.write_text(dirs.docs / "DIRECTORY_LAYOUT.md", layout)
    workspace.write_text(dirs.docs / "STEAM_INPUT_PROFILES.md", steam_input)
    write_doomrunner_setup_guide(dirs, manifest, workspace)
    workspace.write_text(dirs.brutal / "README.md", brutal)
    workspace.write_text(dirs.project_brutality / "README.md", project_brutality)
