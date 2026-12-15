from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from doomdeck.domain.presets import (
    PRESET_MANIFEST_SCHEMA,
    EngineSpec,
    Preset,
    PresetManifest,
)

TEXT_CHARS = st.characters(blacklist_categories=("Cs",), blacklist_characters="\x00")
ANY_TEXT = st.text(TEXT_CHARS, max_size=12)
# Required text fields are stripped on validation, so valid values have no outer whitespace.
REQUIRED_TEXT = st.text(TEXT_CHARS, min_size=1, max_size=12).map(str.strip).filter(bool)
# Path components keep outer whitespace off; see the xfail case below for why.
PATH_PARTS = (
    st.text(st.characters(blacklist_categories=("Cs",), blacklist_characters="/\x00"), min_size=1, max_size=8)
    .map(str.strip)
    .filter(bool)
)
PATHS = st.builds(lambda lead, parts: Path(lead, *parts), st.sampled_from(["/", "~", "doom"]), st.lists(PATH_PARTS, max_size=4))
JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False, allow_infinity=False) | ANY_TEXT,
    lambda children: st.lists(children, max_size=3) | st.dictionaries(ANY_TEXT, children, max_size=3),
    max_leaves=8,
)

ENGINES = st.builds(
    EngineSpec,
    name=REQUIRED_TEXT,
    executable=PATHS,
    family=REQUIRED_TEXT,
    config_directory=PATHS,
    data_directory=PATHS,
)
PRESETS = st.builds(
    Preset,
    name=REQUIRED_TEXT,
    category=REQUIRED_TEXT,
    engine=REQUIRED_TEXT,
    iwad=PATHS,
    config=PATHS,
    autoexec=PATHS,
    launcher=PATHS,
    files=st.lists(PATHS, max_size=3).map(tuple),
    missing_hint=ANY_TEXT,
    notes=ANY_TEXT,
    steam_shortcut_name=ANY_TEXT,
    launch_options=ANY_TEXT,
)
MANIFESTS = st.builds(
    PresetManifest,
    generated_at=REQUIRED_TEXT,
    root=PATHS,
    engine=ENGINES,
    iwad_directory=PATHS,
    pwad_directory=PATHS,
    mod_directories=st.dictionaries(ANY_TEXT, PATHS, max_size=3),
    presets=st.lists(PRESETS, max_size=3).map(tuple),
    # An empty warning is read back as the default warning.
    warning=st.text(TEXT_CHARS, min_size=1, max_size=20),
    content_groups=st.none() | st.dictionaries(ANY_TEXT, JSON_VALUES, max_size=3),
    pwad_display_names=st.none() | st.dictionaries(ANY_TEXT, JSON_VALUES, max_size=3),
    wad_display_names=st.none() | st.dictionaries(ANY_TEXT, JSON_VALUES, max_size=3),
)


@given(MANIFESTS)
def test_preset_manifest_round_trips_through_json(manifest: PresetManifest) -> None:
    text = json.dumps(manifest.as_json_object())

    assert PresetManifest.from_json_object(json.loads(text)) == manifest



@pytest.mark.xfail(
    strict=True,
    reason=(
        "path validators strip text before Path normalization, so each validation pass can expose new "
        "trailing whitespace: '/doom/maps / / ' loads as Path('/doom/maps ') and reloads as "
        "Path('/doom/maps') (src/doomdeck/domain/presets.py:57-61)"
    ),
)
def test_manifest_path_with_whitespace_components_round_trips() -> None:
    manifest = PresetManifest.from_json_object(
        {
            "schema": PRESET_MANIFEST_SCHEMA,
            "generated_at": "2026-01-01T00:00:00Z",
            "root": "/doom",
            "engine": {
                "name": "UZDoom",
                "executable": "/opt/uzdoom",
                "family": "gzdoom",
                "config_directory": "/config",
                "data_directory": "/data",
            },
            "iwad_directory": "/doom/iwads",
            "pwad_directory": "/doom/maps / / ",
            "mod_directories": {},
            "presets": [],
        }
    )

    assert PresetManifest.from_json_object(manifest.as_json_object()) == manifest
