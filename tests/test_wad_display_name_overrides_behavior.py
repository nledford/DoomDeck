from __future__ import annotations

import json
from pathlib import Path

import pytest
from fakes import make_doomrunner_manifest

from doomdeck.application.content_groups import build_installed_content_groups
from doomdeck.domain.models import Dirs
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.presets import PresetManifest

WAD = "custom_map.wad"


def _dirs_with_wad(tmp_path: Path) -> Dirs:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.pwads.mkdir(parents=True)
    (dirs.pwads / WAD).write_bytes(b"wad")
    dirs.doomrunner_config.mkdir(parents=True)
    return dirs


def _wad_display_name(dirs: Dirs, manifest: PresetManifest | None = None) -> str:
    groups = build_installed_content_groups(dirs, manifest)["map_packs"]
    return next(item.display_name for group in groups for item in group.items if item.path == dirs.pwads / WAD)


def _write_overrides(dirs: Dirs, content: str) -> None:
    (dirs.doomrunner_config / "wad-display-names.json").write_text(content, encoding="utf-8")


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        pytest.param({"display_names": {WAD: "  My Map  "}}, "My Map", id="trimmed"),
        pytest.param({WAD: "My Map"}, "My Map", id="bare-object"),
        pytest.param({"display_names": None, WAD: "My Map"}, "My Map", id="null-display-names-uses-bare-object"),
        pytest.param({"display_names": {WAD: 7}}, "7", id="non-text-name-as-text"),
    ],
)
def test_wad_display_name_overrides_file_names_the_wad(tmp_path: Path, overrides: object, expected: str) -> None:
    dirs = _dirs_with_wad(tmp_path)
    _write_overrides(dirs, json.dumps(overrides))

    assert _wad_display_name(dirs) == expected


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(json.dumps({"display_names": {WAD: "   "}}), id="blank-name"),
        pytest.param(json.dumps({"display_names": [WAD]}), id="display-names-not-object"),
        pytest.param(json.dumps([WAD]), id="not-object"),
        pytest.param("{", id="invalid-json"),
    ],
)
def test_unusable_wad_display_name_overrides_keep_the_default_name(tmp_path: Path, content: str) -> None:
    dirs = _dirs_with_wad(tmp_path)
    default = _wad_display_name(dirs)
    _write_overrides(dirs, content)

    assert _wad_display_name(dirs) == default


def test_wad_display_names_prefer_the_file_then_manifest_wad_then_pwad_names(tmp_path: Path) -> None:
    dirs = _dirs_with_wad(tmp_path)
    manifest = make_doomrunner_manifest(dirs).model_copy(update={"pwad_display_names": {WAD: "PWAD name"}})

    assert _wad_display_name(dirs, manifest) == "PWAD name"
    _write_overrides(dirs, json.dumps({"display_names": {WAD: "   "}}))
    assert _wad_display_name(dirs, manifest) == "PWAD name"
    manifest = manifest.model_copy(update={"wad_display_names": {"display_names": {WAD: "WAD name"}}})
    assert _wad_display_name(dirs, manifest) == "WAD name"
    _write_overrides(dirs, json.dumps({"display_names": {WAD: "File name"}}))
    assert _wad_display_name(dirs, manifest) == "File name"
