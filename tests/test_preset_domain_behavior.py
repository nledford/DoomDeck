from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.presets import (
    PRESET_MANIFEST_SCHEMA,
    PRESET_MANIFEST_WARNING,
    EngineSpec,
    Preset,
    PresetManifest,
    parse_preset_manifest,
)


def test_preset_rejects_empty_names() -> None:
    with pytest.raises(DoomDeckError, match="Preset name"):
        Preset(
            name="",
            category="UZDoom",
            engine="UZDoom",
            iwad=Path("/doom/iwads/DOOM2.WAD"),
            config=Path("/doom/configs/uzdoom.ini"),
            autoexec=Path("/doom/configs/autoexec.cfg"),
            launcher=Path("/doom/launchers/UZDoom.sh"),
        )


def test_preset_serializes_existing_manifest_shape() -> None:
    preset = Preset(
        name="Brutal Doom",
        category="Brutal Doom",
        engine="UZDoom",
        iwad=Path("/doom/iwads/DOOM2.WAD"),
        files=(Path("/doom/mods/brutal-doom/brutal-doom.pk3"),),
        config=Path("/doom/configs/uzdoom/modern/uzdoom.ini"),
        autoexec=Path("/doom/configs/uzdoom/modern/autoexec.cfg"),
        launcher=Path("/doom/launchers/Brutal_Doom.sh"),
        missing_hint="Install Brutal Doom.",
        notes="Requires Brutal Doom.",
    )

    assert preset.model_dump(mode="json") == {
        "name": "Brutal Doom",
        "category": "Brutal Doom",
        "engine": "UZDoom",
        "iwad": "/doom/iwads/DOOM2.WAD",
        "files": ["/doom/mods/brutal-doom/brutal-doom.pk3"],
        "config": "/doom/configs/uzdoom/modern/uzdoom.ini",
        "autoexec": "/doom/configs/uzdoom/modern/autoexec.cfg",
        "launcher": "/doom/launchers/Brutal_Doom.sh",
        "missing_hint": "Install Brutal Doom.",
        "notes": "Requires Brutal Doom.",
    }


def test_preset_launch_metadata_is_explicit() -> None:
    preset = Preset(
        name="UZDoom",
        category="UZDoom",
        engine="UZDoom",
        iwad=Path("/doom/iwads/DOOM2.WAD"),
        config=Path("/doom/configs/uzdoom/modern/uzdoom.ini"),
        autoexec=Path("/doom/configs/uzdoom/modern/autoexec.cfg"),
        launcher=Path("/doom/launchers/UZDoom.sh"),
    ).with_launch_metadata("DoomDeck - UZDoom", "-iwad DOOM2.WAD")

    data = preset.model_dump(mode="json")

    assert data["steam_shortcut_name"] == "DoomDeck - UZDoom"
    assert data["launch_options"] == "-iwad DOOM2.WAD"


def test_preset_manifest_serializes_current_schema() -> None:
    manifest = PresetManifest(
        schema=PRESET_MANIFEST_SCHEMA,
        generated_at="2026-06-12T12:00:00",
        root=Path("/doom"),
        engine=EngineSpec(
            name="UZDoom",
            executable=Path("/doom/source-ports/uzdoom/uzdoom.exe"),
            family="UZDoom/ZDoom",
            config_directory=Path("/doom/configs/uzdoom"),
            data_directory=Path("/doom"),
        ),
        iwad_directory=Path("/doom/iwads"),
        pwad_directory=Path("/doom/pwads"),
        mod_directories={
            "brutal_doom": Path("/doom/mods/brutal-doom"),
        },
        presets=(),
        content_groups={"presets": []},
    )

    serialized = manifest.model_dump(mode="json")
    engine = serialized["engine"]

    assert isinstance(engine, dict)
    engine_data = cast(dict[str, object], engine)
    assert serialized["schema"] == "doom-deck-setup/preset-manifest/v1"
    assert engine_data["executable"] == "/doom/source-ports/uzdoom/uzdoom.exe"
    assert serialized["mod_directories"] == {"brutal_doom": "/doom/mods/brutal-doom"}
    assert serialized["content_groups"] == {"presets": []}


def test_preset_manifest_round_trips_from_json_shape(tmp_path: Path) -> None:
    engine = EngineSpec(
        name="UZDoom",
        executable=tmp_path / "uzdoom.exe",
        family="UZDoom/ZDoom",
        config_directory=tmp_path / "configs" / "uzdoom",
        data_directory=tmp_path,
    )
    preset = Preset(
        name="Vanilla Doom",
        category="Vanilla",
        engine="UZDoom",
        iwad=tmp_path / "iwads" / "DOOM2.WAD",
        files=(tmp_path / "mods" / "example.pk3",),
        config=tmp_path / "configs" / "uzdoom.ini",
        autoexec=tmp_path / "configs" / "autoexec.cfg",
        launcher=tmp_path / "launchers" / "Vanilla_Doom.sh",
        missing_hint="Install the mod",
        notes="Generated preset",
    ).with_launch_metadata("DoomDeck - Vanilla Doom", "-iwad DOOM2.WAD")
    manifest = PresetManifest(
        schema=PRESET_MANIFEST_SCHEMA,
        generated_at="2026-06-12T12:00:00",
        root=tmp_path,
        engine=engine,
        iwad_directory=tmp_path / "iwads",
        pwad_directory=tmp_path / "pwads",
        mod_directories={"mods": tmp_path / "mods"},
        presets=(preset,),
        content_groups={"presets": []},
    )

    parsed = PresetManifest.model_validate(manifest.model_dump(mode="json"))

    assert parsed == manifest


def test_preset_from_json_trims_required_text_fields(tmp_path: Path) -> None:
    parsed = Preset.model_validate(
        {
            "name": "  Vanilla Doom  ",
            "category": "  Vanilla  ",
            "engine": "  UZDoom  ",
            "iwad": str(tmp_path / "iwads" / "DOOM2.WAD"),
            "files": [],
            "config": str(tmp_path / "configs" / "uzdoom.ini"),
            "autoexec": str(tmp_path / "configs" / "autoexec.cfg"),
            "launcher": str(tmp_path / "launchers" / "Vanilla_Doom.sh"),
        }
    )

    assert parsed.name == "Vanilla Doom"
    assert parsed.category == "Vanilla"
    assert parsed.engine == "UZDoom"


def test_preset_from_json_rejects_non_text_required_fields(tmp_path: Path) -> None:
    data = {
        "name": 123,
        "category": "Vanilla",
        "engine": "UZDoom",
        "iwad": str(tmp_path / "iwads" / "DOOM2.WAD"),
        "files": [],
        "config": str(tmp_path / "configs" / "uzdoom.ini"),
        "autoexec": str(tmp_path / "configs" / "autoexec.cfg"),
        "launcher": str(tmp_path / "launchers" / "Vanilla_Doom.sh"),
    }

    with pytest.raises(DoomDeckError, match="Preset name"):
        Preset.model_validate(data)


def test_preset_manifest_rejects_malformed_preset_json(tmp_path: Path) -> None:
    engine = EngineSpec(
        name="UZDoom",
        executable=tmp_path / "uzdoom.exe",
        family="UZDoom/ZDoom",
        config_directory=tmp_path / "configs" / "uzdoom",
        data_directory=tmp_path,
    ).model_dump(mode="json")
    data = {
        "schema": "doom-deck-setup/preset-manifest/v1",
        "generated_at": "2026-06-12T12:00:00",
        "warning": "Generated",
        "root": str(tmp_path),
        "engine": engine,
        "iwad_directory": str(tmp_path / "iwads"),
        "pwad_directory": str(tmp_path / "pwads"),
        "mod_directories": {"mods": str(tmp_path / "mods")},
        "presets": {"name": "not-a-list"},
    }

    with pytest.raises(DoomDeckError, match="Preset manifest presets must be a list"):
        PresetManifest.model_validate(data)


def _engine_json() -> dict[str, object]:
    return {
        "name": "UZDoom",
        "executable": "/doom/source-ports/uzdoom/uzdoom.exe",
        "family": "UZDoom/ZDoom",
        "config_directory": "/doom/configs/uzdoom",
        "data_directory": "/doom",
    }


def _preset_json() -> dict[str, object]:
    return {
        "name": "Vanilla Doom",
        "category": "Vanilla",
        "engine": "UZDoom",
        "iwad": "/doom/iwads/DOOM2.WAD",
        "files": ["/doom/mods/example.pk3"],
        "config": "/doom/configs/uzdoom.ini",
        "autoexec": "/doom/configs/autoexec.cfg",
        "launcher": "/doom/launchers/Vanilla_Doom.sh",
    }


def _manifest_json() -> dict[str, object]:
    return {
        "schema": "doom-deck-setup/preset-manifest/v1",
        "generated_at": "2026-06-12T12:00:00",
        "warning": "Generated by a test",
        "root": "/doom",
        "engine": _engine_json(),
        "iwad_directory": "/doom/iwads",
        "pwad_directory": "/doom/pwads",
        "mod_directories": {"mods": "/doom/mods"},
        "presets": [_preset_json()],
    }


def _without(data: dict[str, object], key: str) -> dict[str, object]:
    return {name: value for name, value in data.items() if name != key}


ENGINE_JSON_FIELDS = [
    ("name", "Engine name"),
    ("executable", "Engine executable"),
    ("family", "Engine family"),
    ("config_directory", "Engine config directory"),
    ("data_directory", "Engine data directory"),
]
PRESET_JSON_REQUIRED_FIELDS = [
    ("name", "Preset name"),
    ("category", "Preset category"),
    ("engine", "Preset engine"),
    ("iwad", "Preset IWAD"),
    ("config", "Preset config"),
    ("autoexec", "Preset autoexec"),
    ("launcher", "Preset launcher"),
]
PRESET_JSON_OPTIONAL_FIELDS = [
    ("missing_hint", "Preset missing_hint"),
    ("notes", "Preset notes"),
    ("steam_shortcut_name", "Preset steam_shortcut_name"),
    ("launch_options", "Preset launch_options"),
]
MANIFEST_JSON_REQUIRED_FIELDS = [
    ("schema", "Preset manifest schema"),
    ("generated_at", "Preset manifest generated_at"),
    ("root", "Preset manifest root"),
    ("iwad_directory", "IWAD directory"),
    ("pwad_directory", "PWAD directory"),
]


def _parse_error(parse: Callable[[object], object], data: object) -> str:
    with pytest.raises(DoomDeckError) as error:
        parse(data)
    return str(error.value)


REQUIRED_JSON_FIELDS = [
    *[pytest.param(EngineSpec.model_validate, _engine_json(), key, label, id=f"engine-{key}") for key, label in ENGINE_JSON_FIELDS],
    *[pytest.param(Preset.model_validate, _preset_json(), key, label, id=f"preset-{key}") for key, label in PRESET_JSON_REQUIRED_FIELDS],
    *[
        pytest.param(PresetManifest.model_validate, _manifest_json(), key, label, id=f"manifest-{key}")
        for key, label in MANIFEST_JSON_REQUIRED_FIELDS
    ],
]


@pytest.mark.parametrize(("parse", "data", "key", "label"), REQUIRED_JSON_FIELDS)
@pytest.mark.parametrize(
    ("value", "problem"),
    [(None, "is missing"), (7, "must be text"), ("   ", "must not be empty")],
    ids=["missing", "not-text", "blank"],
)
def test_json_parsers_name_the_invalid_required_field(
    parse: Callable[[object], object], data: dict[str, object], key: str, label: str, value: object, problem: str
) -> None:
    invalid = _without(data, key) if value is None else {**data, key: value}

    assert _parse_error(parse, invalid) == f"{label} {problem}"


@pytest.mark.parametrize(
    ("parse", "label"),
    [
        (EngineSpec.model_validate, "Engine spec"),
        (Preset.model_validate, "Preset"),
        (PresetManifest.model_validate, "Preset manifest"),
    ],
)
def test_json_parsers_require_objects(parse: Callable[[object], object], label: str) -> None:
    assert _parse_error(parse, ["not", "an", "object"]) == f"{label} must be an object"


@pytest.mark.parametrize(("key", "label"), PRESET_JSON_OPTIONAL_FIELDS)
def test_preset_from_json_reports_invalid_optional_text(key: str, label: str) -> None:
    assert _parse_error(Preset.model_validate, {**_preset_json(), key: 7}) == f"{label} must be text"


def test_preset_from_json_treats_missing_or_null_optional_text_as_empty() -> None:
    optional_keys = [key for key, _ in PRESET_JSON_OPTIONAL_FIELDS]
    missing = Preset.model_validate(_without(_preset_json(), "files"))
    null = Preset.model_validate({**_preset_json(), **{key: None for key in optional_keys}})

    for preset in (missing, null):
        assert [getattr(preset, key) for key in optional_keys] == ["", "", "", ""]
    assert missing.files == ()


def test_preset_from_json_names_invalid_files() -> None:
    preset_json = _preset_json()

    assert _parse_error(Preset.model_validate, {**preset_json, "files": "a.pk3"}) == "Preset files must be a list"
    assert _parse_error(Preset.model_validate, {**preset_json, "files": [7]}) == "Preset file must be text"
    assert _parse_error(Preset.model_validate, {**preset_json, "files": [" "]}) == "Preset file must not be empty"


def test_preset_manifest_from_json_names_invalid_sections() -> None:
    manifest_json = _manifest_json()
    parse = PresetManifest.model_validate

    assert _parse_error(parse, {**manifest_json, "schema": "other/v2"}) == "Unsupported preset manifest schema: other/v2"
    assert _parse_error(parse, _without(manifest_json, "engine")) == "Preset manifest engine is missing"
    assert _parse_error(parse, _without(manifest_json, "mod_directories")) == "Preset manifest mod_directories is missing"
    assert (
        _parse_error(parse, {**manifest_json, "mod_directories": []})
        == "Preset manifest mod_directories must be an object"
    )
    assert _parse_error(parse, {**manifest_json, "mod_directories": {"mods": 7}}) == "Mod directory mods must be text"
    assert _parse_error(parse, _without(manifest_json, "presets")) == "Preset manifest presets is missing"
    assert _parse_error(parse, {**manifest_json, "presets": {"name": "Doom"}}) == "Preset manifest presets must be a list"
    assert _parse_error(parse, {**manifest_json, "warning": 7}) == "Preset manifest warning must be text"
    assert (
        _parse_error(parse, {**manifest_json, "content_groups": []})
        == "Preset manifest content_groups must be an object"
    )


def test_preset_manifest_json_round_trip_keeps_custom_warning_and_metadata() -> None:
    manifest = PresetManifest.model_validate(
        {
            **_manifest_json(),
            "presets": [{**_preset_json(), "missing_hint": "Install it", "notes": "Note"}],
            "content_groups": {"wads": []},
            "pwad_display_names": {"b.wad": "Map Pack B"},
            "wad_display_names": {"DOOM2.WAD": "Doom II"},
        }
    )

    assert manifest.warning == "Generated by a test"
    assert manifest.pwad_display_names == {"b.wad": "Map Pack B"}
    assert manifest.wad_display_names == {"DOOM2.WAD": "Doom II"}
    assert manifest.model_dump(mode="json")["wad_display_names"] == {"DOOM2.WAD": "Doom II"}
    assert PresetManifest.model_validate(manifest.model_dump(mode="json")) == manifest


def test_preset_manifest_falls_back_to_default_warning() -> None:
    manifest = PresetManifest.model_validate({**_manifest_json(), "warning": ""})

    assert manifest.warning == PRESET_MANIFEST_WARNING


def test_preset_launch_metadata_keeps_every_other_field() -> None:
    preset = Preset.model_validate({**_preset_json(), "missing_hint": "Install it", "notes": "Note"})

    updated = preset.with_launch_metadata("  DoomDeck - Vanilla Doom  ", "-iwad DOOM2.WAD")

    assert updated == preset.model_copy(
        update={"steam_shortcut_name": "DoomDeck - Vanilla Doom", "launch_options": "-iwad DOOM2.WAD"}
    )


def test_preset_launch_metadata_requires_a_shortcut_name() -> None:
    preset = Preset.model_validate(_preset_json())

    with pytest.raises(DoomDeckError) as error:
        preset.with_launch_metadata(" ", "-iwad DOOM2.WAD")

    assert str(error.value) == "Steam shortcut name must not be empty"


def test_preset_manifest_content_groups_keep_every_other_field() -> None:
    manifest = PresetManifest.model_validate(
        {
            **_manifest_json(),
            "pwad_display_names": {"b.wad": "Map Pack B"},
            "wad_display_names": {"DOOM2.WAD": "Doom II"},
        }
    ).model_copy(update={"manifest_schema": "doom-deck-setup/preset-manifest/v0"})

    updated = manifest.with_content_groups({"wads": []})

    assert updated == manifest.model_copy(update={"content_groups": {"wads": []}})


@pytest.mark.parametrize("schema", [PRESET_MANIFEST_SCHEMA, "other/v2"])
def test_preset_manifest_reads_its_schema_only_from_the_schema_key(schema: str) -> None:
    manifest_json = {**_without(_manifest_json(), "schema"), "manifest_schema": schema}

    assert _parse_error(parse_preset_manifest, manifest_json) == "Preset manifest schema is missing"


@pytest.mark.parametrize("key", ["pwad_display_names", "wad_display_names"])
@pytest.mark.parametrize("value", ["x", [1], 7], ids=["text", "list", "number"])
def test_preset_manifest_drops_display_names_that_are_not_objects(key: str, value: object) -> None:
    manifest = PresetManifest.model_validate({**_manifest_json(), key: value})

    assert getattr(manifest, key) is None
    assert key not in manifest.model_dump(mode="json")


def test_preset_manifest_problems_outside_the_field_rules_still_raise_doomdeck_errors() -> None:
    # JSON keys are always text, so a number key reaches pydantic's own checks rather than a DoomDeck rule.
    error = _parse_error(parse_preset_manifest, {**_manifest_json(), "content_groups": {1: []}})

    assert error.startswith("Preset manifest: content_groups.1.[key]: ")


def test_preset_manifest_parser_reports_field_rules_unchanged() -> None:
    assert parse_preset_manifest(_manifest_json()) == PresetManifest.model_validate(_manifest_json())
    assert _parse_error(parse_preset_manifest, _without(_manifest_json(), "presets")) == "Preset manifest presets is missing"
