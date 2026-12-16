from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fakes import (
    TEST_LOGGER,
    file_workspace,
    make_doomrunner_manifest,
    make_doomrunner_preset,
)

from doomdeck.application.docs import render_content_group_guide, write_docs
from doomdeck.domain.graphics import GraphicsSettings
from doomdeck.domain.models import Dirs
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.presets import PRESET_MANIFEST_SCHEMA, EngineSpec, PresetManifest
from doomdeck.domain.proton import proton_windows_path


def _manifest(content_groups: dict[str, object] | None) -> PresetManifest:
    root = Path("/doom")
    return PresetManifest(
        schema=PRESET_MANIFEST_SCHEMA,
        generated_at="2026-06-12T12:00:00",
        root=root,
        engine=EngineSpec(
            name="UZDoom",
            executable=root / "source-ports" / "uzdoom" / "uzdoom.exe",
            family="UZDoom/ZDoom",
            config_directory=root / "configs" / "uzdoom",
            data_directory=root,
        ),
        iwad_directory=root / "iwads",
        pwad_directory=root / "pwads",
        mod_directories={},
        presets=(),
    ).model_copy(update={"content_groups": content_groups})


def test_content_group_guide_renders_known_sections() -> None:
    guide = render_content_group_guide(
        _manifest(
            {
                "presets": [
                    {
                        "id": "brutal-doom-forks",
                        "display_name": "Brutal Doom forks",
                        "items": [
                            {
                                "id": "preset:brutal-doom",
                                "display_name": "Brutal Doom",
                                "path": "/doom/launchers/Brutal_Doom.sh",
                            }
                        ],
                    }
                ]
            }
        )
    )

    assert "## Automatic Content Groups" in guide
    assert "### Preset Groups" in guide
    assert "#### Brutal Doom forks" in guide
    assert "`Brutal Doom` - `/doom/launchers/Brutal_Doom.sh`" in guide


def test_content_group_guide_ignores_invalid_content_group_shape() -> None:
    assert render_content_group_guide(_manifest(None)) == ""
    assert render_content_group_guide(_manifest({"presets": "not a list"})) == ""


def test_content_group_guide_renders_every_section_and_falls_back_for_missing_names() -> None:
    guide = render_content_group_guide(
        _manifest(
            {
                "presets": "not a list",
                "map_packs": [
                    "not a group",
                    {"id": "sigil", "items": "not a list"},
                    {"display_name": "Master Levels", "items": ["not an item", {"id": "attack"}, {"display_name": "Black Tower", "path": ""}]},
                ],
                "mods": [
                    {"items": [{"path": "/doom/mods/hud.pk3"}]},
                    {"display_name": "Gameplay", "items": [{"display_name": "Brutal Doom", "path": "/doom/mods/brutal-doom.pk3"}]},
                ],
            }
        )
    )

    assert guide == (
        "\n## Automatic Content Groups\n\nDoomDeck writes group metadata separately from launchable items. Group headings are labels only;"
        " the entries listed under them remain the selectable presets, WADs, map packs, and mods.\n"
        "\n### Map Pack Groups\n"
        "\n#### sigil\n"
        "\n#### Master Levels\n"
        "- `attack`\n"
        "- `Black Tower`\n"
        "\n### Mod Groups\n"
        "\n#### Group\n"
        "- `item` - `/doom/mods/hud.pk3`\n"
        "\n#### Gameplay\n"
        "- `Brutal Doom` - `/doom/mods/brutal-doom.pk3`\n"
    )


def _write_docs(dirs: Dirs, **overrides: Any) -> None:
    manifest = make_doomrunner_manifest(
        dirs,
        make_doomrunner_preset(dirs, "Brutal Doom", "brutal", (dirs.brutal / "brutal-doom.pk3", dirs.mods / "hud.pk3")),
        make_doomrunner_preset(dirs, "Classic Doom", "classic"),
        content_groups={"mods": [{"display_name": "Gameplay", "items": [{"display_name": "Brutal Doom"}]}]},
    )
    arguments: dict[str, Any] = {
        "appid": "2280",
        "brutal_doom_source_url": "https://www.moddb.com/mods/brutal-doom",
        "project_brutality_repo": "pa1nki113r/Project_Brutality",
        **overrides,
    }
    write_docs(dirs, manifest, None, None, file_workspace(dirs.backups), TEST_LOGGER, **arguments)


def test_write_docs_writes_each_guide_under_its_documented_name(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    _write_docs(dirs)

    assert sorted(path.name for path in dirs.docs.iterdir()) == ["DIRECTORY_LAYOUT.md", "DOOM_RUNNER_SETUP.md", "STEAM_INPUT_PROFILES.md"]
    assert (dirs.brutal / "README.md").is_file()
    assert (dirs.project_brutality / "README.md").is_file()


def test_doom_runner_setup_guide_lists_the_generated_paths_and_every_preset(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    _write_docs(dirs)

    guide = (dirs.docs / "DOOM_RUNNER_SETUP.md").read_text(encoding="utf-8")
    assert guide.startswith("# Doom Runner Setup Guide\n")
    assert f"\n`{dirs.doomrunner / 'options.json'}`\n" in guide
    assert f"\n`{dirs.doomrunner_config / 'preset-manifest.json'}`\n" in guide
    assert f"   - Executable path: `{proton_windows_path(dirs.uzdoom / 'uzdoom.exe')}`\n" in guide
    assert f"   - Config directory: `{proton_windows_path(dirs.uzdoom_config)}`\n" in guide
    assert f"   - Data directory: `{proton_windows_path(dirs.root)}`\n" in guide
    assert (
        f"- `Brutal Doom`\n  - IWAD: `{dirs.iwads / 'DOOM2.WAD'}`\n  - Config: `{dirs.uzdoom_config / 'brutal' / 'uzdoom.ini'}`\n"
        f"  - Autoexec: `{dirs.uzdoom_config / 'brutal' / 'autoexec.cfg'}`\n"
        f"  - Files/mods: `{dirs.brutal / 'brutal-doom.pk3'}, {dirs.mods / 'hud.pk3'}`\n"
    ) in guide
    assert "- `Classic Doom`\n" in guide
    assert "  - Files/mods: `none`\n" in guide
    assert "\n#### Gameplay\n- `Brutal Doom`\n\n## Preset launchers\n" in guide


def _steam_input_guide(dirs: Dirs) -> str:
    return (dirs.docs / "STEAM_INPUT_PROFILES.md").read_text(encoding="utf-8")


def test_steam_input_guide_describes_the_deck_profile_by_default(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    _write_docs(dirs)

    guide = _steam_input_guide(dirs)
    assert "\nOn Steam Deck, DoomDeck generates and deploys the Steam Deck profile described below.\n" in guide
    assert f"\n`{dirs.steam_input_config / 'doomrunner' / 'controller_neptune.vdf'}`\n" in guide
    assert "The saved graphics selection is the selected device's defaults. Existing" in guide


def test_steam_input_guide_says_no_deck_profile_is_deployed_off_the_deck(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    _write_docs(dirs, deck=False)

    assert "\nThis installation does not deploy a Steam Deck profile. Configure your controller in Steam Input if needed.\n" in _steam_input_guide(dirs)


@pytest.mark.parametrize(
    ("graphics", "description"),
    [
        (GraphicsSettings("custom", 1920, 1080, 0, 1), "the saved custom preset, resolution 1920x1080, FPS uncapped, and Doom Runner monitor index 1"),
        (GraphicsSettings("high", fps=1), "the saved high preset, resolution game default, FPS 1, and Doom Runner monitor index 0"),
        (GraphicsSettings("balanced"), "the saved balanced preset, resolution game default, FPS preset default, and Doom Runner monitor index 0"),
    ],
)
def test_steam_input_guide_describes_the_saved_graphics_selection(tmp_path: Path, graphics: GraphicsSettings, description: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    _write_docs(dirs, graphics=graphics)

    assert f"The saved graphics selection is {description}. Existing" in _steam_input_guide(dirs)


def test_mod_readmes_name_the_managed_files_before_they_are_downloaded(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")

    _write_docs(dirs)

    brutal = (dirs.brutal / "README.md").read_text(encoding="utf-8")
    assert "\nManaged file:\n\n`not found yet`\n" in brutal
    assert f"\nMetadata:\n\n`{dirs.brutal / 'brutal-doom.json'}`\n" in brutal
    project_brutality = (dirs.project_brutality / "README.md").read_text(encoding="utf-8")
    assert f"\nManaged file:\n\n`{dirs.project_brutality / 'project-brutality.pk3'}`\n" in project_brutality
