from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import cast

import pytest
from fakes import (
    FakeClock,
    file_workspace,
    make_doomrunner_manifest,
    make_doomrunner_preset,
)

from doomdeck.application.content_groups import (
    build_content_groups,
    build_installed_content_groups,
    infer_group_id,
    serialize_content_groups,
)
from doomdeck.application.launchers import (
    read_existing_preset_manifest,
    write_content_group_metadata,
)
from doomdeck.application.presets import build_preset_manifest
from doomdeck.domain.content import ContentGroup, ContentItem
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.presets import (
    PRESET_MANIFEST_SCHEMA,
    EngineSpec,
    Preset,
    PresetManifest,
)


def group_names(groups):
    return {group.id: [item.display_name for item in group.items] for group in groups}


def test_grouping_known_related_content_by_metadata_and_paths(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    master = dirs.pwads / "MasterLevels" / "ATTACK.WAD"
    dtwid = dirs.pwads / "DTWID.WAD"
    brutal = dirs.mods / "brutal-doom" / "brutal-doom.pk3"
    weapon = dirs.mods / "arsenal" / "Combined_Arms.pk3"
    texture = dirs.mods / "textures" / "NeuralUpscale.pk3"
    visor = dirs.mods / "hud" / "visor-hud.pk3"
    music = dirs.mods / "music" / "Roland_MIDI_music.pk3"
    for path in [master, dtwid, brutal, weapon, texture, visor, music]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"content")

    grouped = build_installed_content_groups(
        dirs,
        PresetManifest(
            schema=PRESET_MANIFEST_SCHEMA,
            generated_at="2026-06-12T12:00:00",
            root=dirs.root,
            engine=EngineSpec(
                name="UZDoom",
                executable=dirs.uzdoom / "uzdoom.exe",
                family="UZDoom/ZDoom",
                config_directory=dirs.uzdoom_config,
                data_directory=dirs.root,
            ),
            iwad_directory=dirs.iwads,
            pwad_directory=dirs.pwads,
            mod_directories={},
            presets=(
                Preset(
                    name="Project Brutality",
                    category="Brutal Doom",
                    engine="UZDoom",
                    iwad=dirs.iwads / "DOOM2.WAD",
                    config=dirs.uzdoom_config / "project-brutality" / "uzdoom.ini",
                    autoexec=dirs.uzdoom_config / "project-brutality" / "autoexec.cfg",
                    launcher=dirs.launchers / "Project_Brutality.sh",
                ),
            ),
        ),
    )

    assert group_names(grouped["presets"]) == {"brutal-doom-forks": ["Project Brutality"]}
    assert group_names(grouped["map_packs"]) == {
        "master-levels": ["ATTACK"],
        "map-packs": ["Doom The Way ID Did"],
    }
    assert group_names(grouped["mods"]) == {
        "brutal-doom-forks": ["brutal-doom"],
        "weapon-mods": ["Combined_Arms"],
        "textures": ["NeuralUpscale"],
        "visors": ["visor-hud"],
        "music": ["Roland_MIDI_music"],
    }


def test_grouping_ignores_folder_names_above_the_managed_folder(tmp_path) -> None:
    grouped_by_root = {}
    for parent in ("plain", "mattc"):
        dirs = build_dirs(tmp_path / parent / "Doom")
        for path in (dirs.iwads / "DOOM2.WAD", dirs.pwads / "custom_map.wad", dirs.mods / "mystery-addon.pk3"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"content")
        manifest = build_preset_manifest(dirs, None, None, FakeClock())
        grouped = build_installed_content_groups(dirs, manifest)
        grouped_by_root[parent] = {section: group_names(groups) for section, groups in grouped.items()}

    assert grouped_by_root["mattc"] == grouped_by_root["plain"] == {
        "presets": {"other": ["UZDoom", "Vanilla Doom"]},
        "map_packs": {"other": ["Custom Map"]},
        "mods": {"other": ["mystery-addon"]},
    }


def test_items_outside_the_managed_folder_are_grouped_by_their_own_name(tmp_path) -> None:
    outside = ContentItem(
        id="mod:outside",
        display_name="mystery-addon",
        kind="mod",
        path=tmp_path / "weapons" / "mystery-addon.pk3",
    )

    groups = build_content_groups([outside], tmp_path / "Doom")

    assert group_names(groups) == {"other": ["mystery-addon"]}


@pytest.mark.parametrize(
    ("relative_path", "kind", "group_id"),
    [
        # Group terms inside ordinary words must not match.
        ("mods/Pitch Black/pitchblack.pk3", "mod", "other"),
        ("mods/Watchtower.pk3", "mod", "other"),
        ("mods/ghost/ghostly.pk3", "mod", "other"),
        ("mods/hostile/x.pk3", "mod", "other"),
        ("mods/Hudson/hudson.pk3", "mod", "other"),
        ("mods/burgundy.pk3", "mod", "other"),
        ("mods/HUDson.pk3", "mod", "other"),
        ("mods/Rev2.pk3", "mod", "other"),
        ("mods/HXRTC.pk3", "mod", "other"),
        # Whole words, plurals, and camel-case or glued spellings match.
        ("mods/Aliens TC/aliens.pk3", "mod", "total-conversions"),
        ("mods/Doom_OST.pk3", "mod", "music"),
        ("mods/LiteHUD.pk3", "mod", "visors"),
        ("mods/Guns_Galore.pk3", "mod", "weapon-mods"),
        ("mods/NeuralUpscale.pk3", "mod", "textures"),
        ("mods/ProjectBrutality.pk3", "mod", "brutal-doom-forks"),
        ("mods/brutaldoom-v21.pk3", "mod", "brutal-doom-forks"),
        ("mods/MonstersOnly.pk3", "mod", "mutators"),
        ("pwads/masterlevels/attack.wad", "map_pack", "master-levels"),
        ("pwads/MasterLevels.wad", "map_pack", "master-levels"),
        ("pwads/Master Levels/attack.wad", "map_pack", "master-levels"),
        ("pwads/megawads/community.wad", "map_pack", "map-packs"),
        ("pwads/Episode1.wad", "map_pack", "map-packs"),
        ("pwads/MegaWAD.wad", "map_pack", "map-packs"),
        ("mods/D2OST.pk3", "mod", "music"),
        # Glued acronyms and versions.
        ("mods/HUDLite.pk3", "mod", "visors"),
        ("mods/LiteHUDv2.1.pk3", "mod", "visors"),
        ("mods/OSTPack.pk3", "mod", "music"),
        ("mods/Doom_OSTv2.pk3", "mod", "music"),
        ("mods/MIDIPack.pk3", "mod", "music"),
        ("pwads/SIGILv1_21.wad", "map_pack", "map-packs"),
        ("pwads/sigilv1.wad", "map_pack", "map-packs"),
        # Lowercase compounds.
        ("mods/weaponmods/a.pk3", "mod", "weapon-mods"),
        ("mods/smoothweapons.pk3", "mod", "weapon-mods"),
        ("mods/armoryplus.pk3", "mod", "weapon-mods"),
        ("mods/texturepacks/a.pk3", "mod", "textures"),
        ("mods/doomtextures.pk3", "mod", "textures"),
        ("mods/voxeldoom.pk3", "mod", "textures"),
        ("mods/neuralupscale2x.pk3", "mod", "textures"),
        ("mods/musicpacks/a.pk3", "mod", "music"),
        ("mods/midipack.pk3", "mod", "music"),
        ("mods/hudmods/a.pk3", "mod", "visors"),
        ("mods/minihud.pk3", "mod", "visors"),
        ("mods/smoothcrosshair.pk3", "mod", "visors"),
        ("mods/gameplaymods/a.pk3", "mod", "mutators"),
        ("mods/randomizerremix.pk3", "mod", "mutators"),
        ("pwads/mapsets/a.wad", "map_pack", "map-packs"),
        ("pwads/mapsofchaos.wad", "map_pack", "map-packs"),
        ("pwads/mapset.wad", "map_pack", "map-packs"),
        ("pwads/dtwidlostepisodes.wad", "map_pack", "map-packs"),
    ],
)
def test_group_terms_match_intended_names_and_folders(tmp_path, relative_path, kind, group_id) -> None:
    root = tmp_path / "Doom"
    path = root / relative_path
    item = ContentItem(id=f"{kind}:item", display_name=path.stem, kind=kind, path=path)

    assert [group.id for group in build_content_groups([item], root)] == [group_id]


def test_unknown_items_are_kept_in_other_group(tmp_path) -> None:
    unknown = ContentItem(
        id="mod:unknown",
        display_name="mystery-addon",
        kind="mod",
        path=tmp_path / "mystery-addon.pk3",
    )

    groups = build_content_groups([unknown], tmp_path)

    assert group_names(groups) == {"other": ["mystery-addon"]}


def test_custom_wad_friendly_name_keeps_original_path(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    wad_path = dirs.pwads / "DTWID.wad"
    wad_path.parent.mkdir(parents=True)
    wad_path.write_bytes(b"wad")

    groups = build_installed_content_groups(dirs, None)
    serialized = serialize_content_groups(groups["map_packs"])

    assert serialized[0]["items"] == [
        {
            "id": "map_pack:pwads-dtwid-wad",
            "display_name": "Doom The Way ID Did",
            "kind": "map_pack",
            "path": str(wad_path),
            "selectable": True,
        }
    ]
    assert wad_path.exists()


def test_unknown_wad_display_name_fallback_is_clean(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    wad_path = dirs.pwads / "my_unknown-map.v2.wad"
    wad_path.parent.mkdir(parents=True)
    wad_path.write_bytes(b"wad")

    groups = build_installed_content_groups(dirs, None)

    assert group_names(groups["map_packs"]) == {"other": ["My Unknown Map V2"]}


def test_user_wad_display_name_override_wins(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    wad_path = dirs.pwads / "ambiguous.wad"
    wad_path.parent.mkdir(parents=True)
    wad_path.write_bytes(b"wad")
    dirs.doomrunner_config.mkdir(parents=True)
    (dirs.doomrunner_config / "wad-display-names.json").write_text(
        json.dumps(
            {
                "schema": "doom-deck-setup/wad-display-names/v1",
                "display_names": {
                    "ambiguous.wad": "Community MegaWAD",
                },
            }
        ),
        encoding="utf-8",
    )

    groups = build_installed_content_groups(dirs, None)

    assert group_names(groups["map_packs"]) == {"map-packs": ["Community MegaWAD"]}


def test_duplicate_display_names_keep_distinct_paths(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    first = dirs.pwads / "set-a" / "DTWID.wad"
    second = dirs.pwads / "set-b" / "DTWID.wad"
    for path in [first, second]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"wad")

    groups = build_installed_content_groups(dirs, None)
    serialized = serialize_content_groups(groups["map_packs"])
    items = serialized[0]["items"]
    assert isinstance(items, list)
    typed_items: list[dict[str, object]] = []
    for item in items:
        assert isinstance(item, dict)
        typed_items.append({str(key): value for key, value in item.items()})

    assert [item["display_name"] for item in typed_items] == ["Doom The Way ID Did", "Doom The Way ID Did"]
    assert [item["path"] for item in typed_items] == [str(first), str(second)]
    assert [item["id"] for item in typed_items] == ["map_pack:pwads-set-a-dtwid-wad", "map_pack:pwads-set-b-dtwid-wad"]


def test_newly_added_wad_and_mod_appear_in_groups_on_refresh(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.pwads.mkdir(parents=True)
    dirs.mods.mkdir(parents=True)

    first_refresh = build_installed_content_groups(dirs, None)
    assert first_refresh["map_packs"] == []
    assert first_refresh["mods"] == []

    (dirs.pwads / "MasterLevels.wad").write_bytes(b"wad")
    (dirs.mods / "textures" / "NeuralUpscale.pk3").parent.mkdir(parents=True)
    (dirs.mods / "textures" / "NeuralUpscale.pk3").write_bytes(b"mod")

    refreshed = build_installed_content_groups(dirs, None)

    assert group_names(refreshed["map_packs"]) == {"master-levels": ["MasterLevels"]}
    assert group_names(refreshed["mods"]) == {"textures": ["NeuralUpscale"]}


def test_group_headers_are_not_serialized_as_selectable_items(tmp_path) -> None:
    item = ContentItem(
        id="map:dtwid",
        display_name="DTWID",
        kind="map_pack",
        path=tmp_path / "DTWID.WAD",
    )

    serialized = serialize_content_groups(build_content_groups([item], tmp_path))

    assert "path" not in serialized[0]
    assert "selectable" not in serialized[0]
    assert serialized[0]["items"] == [
        {
            "id": "map:dtwid",
            "display_name": "DTWID",
            "kind": "map_pack",
            "path": str(tmp_path / "DTWID.WAD"),
            "selectable": True,
        }
    ]


def test_group_and_item_ordering_is_deterministic(tmp_path) -> None:
    items = [
        ContentItem("mod:z", "zeta weapon", "mod", tmp_path / "zeta-weapon.pk3"),
        ContentItem("mod:a", "alpha weapon", "mod", tmp_path / "alpha-weapon.pk3"),
        ContentItem("mod:t", "texture pack", "mod", tmp_path / "texture-pack.pk3"),
        ContentItem("mod:o", "unknown", "mod", tmp_path / "unknown.pk3"),
    ]

    groups = build_content_groups(items, tmp_path)

    assert [(group.id, [item.display_name for item in group.items]) for group in groups] == [
        ("weapon-mods", ["alpha weapon", "zeta weapon"]),
        ("textures", ["texture pack"]),
        ("other", ["unknown"]),
    ]


def test_preset_manifest_keeps_existing_presets_and_adds_separate_groups(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    dirs.brutal.mkdir(parents=True)
    (dirs.brutal / "brutal-doom.pk3").write_bytes(b"brutal")

    manifest = json.loads(json.dumps(build_preset_manifest(dirs, None, None, FakeClock()).model_dump(mode="json")))

    presets = {preset["name"]: preset for preset in manifest["presets"]}
    assert presets["Brutal Doom"]["files"] == [str(dirs.brutal / "brutal-doom.pk3")]
    assert manifest["content_groups"]["presets"][0]["id"] == "brutal-doom-forks"
    assert all("content_groups" not in preset for preset in manifest["presets"])


def test_content_group_serializes_items_with_sorted_metadata() -> None:
    group = ContentGroup(
        id="map-packs",
        display_name="Map Packs",
        sort_order=20,
        items=(
            ContentItem(
                id="sigil",
                display_name="SIGIL",
                kind="wad",
                path=Path("/doom/pwads/SIGIL.WAD"),
                metadata={"title": "SIGIL", "author": "John Romero"},
            ),
            ContentItem(id="map-packs-header", display_name="Map Packs", kind="group", selectable=False),
        ),
    )

    serialized = group.as_json_object()

    assert serialized == {
        "id": "map-packs",
        "display_name": "Map Packs",
        "sort_order": 20,
        "items": [
            {
                "id": "sigil",
                "display_name": "SIGIL",
                "kind": "wad",
                "path": "/doom/pwads/SIGIL.WAD",
                "selectable": True,
                "metadata": {"author": "John Romero", "title": "SIGIL"},
            },
            {"id": "map-packs-header", "display_name": "Map Packs", "kind": "group", "selectable": False},
        ],
    }
    assert json.dumps(serialized).index('"author"') < json.dumps(serialized).index('"title"')
def test_existing_manifest_display_names_survive_content_group_refresh(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.iwads.mkdir(parents=True)
    (dirs.iwads / "DOOM2.WAD").write_bytes(b"iwad")
    dirs.pwads.mkdir(parents=True)
    (dirs.pwads / "custom_map.wad").write_bytes(b"wad")
    manifest_data = build_preset_manifest(dirs, None, None, FakeClock()).model_dump(mode="json")
    manifest_data["pwad_display_names"] = {"custom_map.wad": "My Custom Map"}
    dirs.doomrunner_config.mkdir(parents=True)
    (dirs.doomrunner_config / "preset-manifest.json").write_text(json.dumps(manifest_data), encoding="utf-8")

    manifest = read_existing_preset_manifest(dirs)
    assert manifest is not None
    content_groups = write_content_group_metadata(dirs, manifest, file_workspace(dirs.backups), logging.getLogger("test"))

    items = [item for group in content_groups["map_packs"] for item in cast(list[dict[str, object]], group["items"])]
    assert [item["display_name"] for item in items] == ["My Custom Map"]
    assert manifest.with_content_groups(content_groups).model_dump(mode="json")["pwad_display_names"] == {"custom_map.wad": "My Custom Map"}


def test_unreadable_existing_manifest_is_treated_as_missing(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.doomrunner_config.mkdir(parents=True)
    manifest_path = dirs.doomrunner_config / "preset-manifest.json"

    assert read_existing_preset_manifest(dirs) is None
    for content in ("{invalid", "[]", '{"schema": "doom-deck-setup/preset-manifest/v1"}'):
        manifest_path.write_text(content, encoding="utf-8")
        assert read_existing_preset_manifest(dirs) is None


@pytest.mark.parametrize("listed", [("Doom.wad", "doom.wad"), ("doom.wad", "Doom.wad")])
def test_wads_whose_names_differ_only_in_case_keep_a_fixed_order(
    tmp_path, monkeypatch: pytest.MonkeyPatch, listed: tuple[str, str]
) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    dirs.pwads.mkdir(parents=True)
    for name in listed:
        (dirs.pwads / name).write_bytes(b"wad")
    # The filesystem decides listing order; serve both orders so the result cannot depend on it.
    real_rglob = Path.rglob

    def listing_in_order(self: Path, pattern: str):
        if self == dirs.pwads:
            return iter([dirs.pwads / name for name in listed])
        return real_rglob(self, pattern)

    monkeypatch.setattr(Path, "rglob", listing_in_order)

    groups = build_installed_content_groups(dirs, None)

    items = [item for group in serialize_content_groups(groups["map_packs"]) for item in cast(list[dict[str, object]], group["items"])]
    assert [item["path"] for item in items] == [str(dirs.pwads / "Doom.wad"), str(dirs.pwads / "doom.wad")]


def test_explicit_group_id_wins_over_the_name(tmp_path) -> None:
    item = ContentItem("mod:brutal", "Brutal Doom", "mod", tmp_path / "brutal-doom.pk3", metadata={"group_id": "music"})

    assert infer_group_id(item, tmp_path) == "music"


@pytest.mark.parametrize("key", ["group", "category", "name", "source_title"])
def test_group_metadata_wins_over_folders_and_the_name(tmp_path, key: str) -> None:
    item = ContentItem("mod:pack", "Brightmaps", "mod", tmp_path / "textures" / "brightmaps.pk3", metadata={key: "Weapons"})

    assert infer_group_id(item, tmp_path) == "weapon-mods"


def test_item_without_a_path_is_grouped_by_its_name(tmp_path) -> None:
    assert infer_group_id(ContentItem("mod:hud", "Mini HUD", "mod"), tmp_path) == "visors"
    assert infer_group_id(ContentItem("mod:unknown", "mystery-addon", "mod"), tmp_path) == "other"


def test_items_with_the_same_name_are_ordered_by_path_before_id(tmp_path) -> None:
    items = [
        ContentItem("mod:a", "weapon", "mod", tmp_path / "b.pk3"),
        ContentItem("mod:b", "weapon", "mod", tmp_path / "a.pk3"),
        ContentItem("mod:c", "weapon", "mod"),
    ]

    [group] = build_content_groups(items, tmp_path)

    assert [item.id for item in group.items] == ["mod:c", "mod:b", "mod:a"]


@pytest.mark.parametrize(("name", "item_id"), [("(Brutal Doom)", "preset:brutal-doom"), ("!!!", "preset:item")])
def test_preset_item_ids_are_slugs_of_the_preset_name(tmp_path, name: str, item_id: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    manifest = make_doomrunner_manifest(dirs, make_doomrunner_preset(dirs, name, "classic"))

    groups = build_installed_content_groups(dirs, manifest)

    assert [item.id for group in groups["presets"] for item in group.items] == [item_id]


@pytest.mark.parametrize("key", ["pwads/set-a/ambiguous.wad", "set-a/ambiguous.wad"])
def test_wad_display_name_override_matches_a_path_inside_the_managed_folder(tmp_path, key: str) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    wad_path = dirs.pwads / "set-a" / "ambiguous.wad"
    wad_path.parent.mkdir(parents=True)
    wad_path.write_bytes(b"wad")
    other = dirs.pwads / "set-b" / "ambiguous.wad"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"wad")
    dirs.doomrunner_config.mkdir(parents=True)
    (dirs.doomrunner_config / "wad-display-names.json").write_text(
        json.dumps({"schema": "doom-deck-setup/wad-display-names/v1", "display_names": {key: "Community MegaWAD"}}),
        encoding="utf-8",
    )

    groups = build_installed_content_groups(dirs, None)

    assert group_names(groups["map_packs"]) == {"map-packs": ["Community MegaWAD"], "other": ["ambiguous"]}


@pytest.mark.usefixtures("ascii_locale")
def test_wad_display_name_overrides_file_is_read_as_utf8_under_any_locale(tmp_path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    wad_path = dirs.pwads / "ambiguous.wad"
    wad_path.parent.mkdir(parents=True)
    wad_path.write_bytes(b"wad")
    dirs.doomrunner_config.mkdir(parents=True)
    (dirs.doomrunner_config / "wad-display-names.json").write_text(
        json.dumps({"schema": "doom-deck-setup/wad-display-names/v1", "display_names": {"ambiguous.wad": "Énigme"}}, ensure_ascii=False),
        encoding="utf-8",
    )

    groups = build_installed_content_groups(dirs, None)

    assert group_names(groups["map_packs"]) == {"other": ["Énigme"]}
