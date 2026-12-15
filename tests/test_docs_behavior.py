from __future__ import annotations

from pathlib import Path

from doomdeck.application.docs import render_content_group_guide
from doomdeck.domain.presets import PRESET_MANIFEST_SCHEMA, EngineSpec, PresetManifest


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
