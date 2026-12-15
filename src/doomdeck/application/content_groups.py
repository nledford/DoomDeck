"""Build grouped views of installed DoomDeck content."""
from __future__ import annotations

import dataclasses
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import cast

from doomdeck.domain.content import ContentGroup, ContentItem
from doomdeck.domain.models import Dirs
from doomdeck.domain.mods import BRUTAL_DOOM_MOD, PROJECT_BRUTALITY_MOD
from doomdeck.domain.presets import PresetManifest
from doomdeck.domain.wads import PWAD_DISPLAY_NAME_OVERRIDES_FILE, pwad_display_name

CONTENT_GROUP_SCHEMA = "doom-deck-setup/content-groups/v1"
CONTENT_SUFFIXES = {".pk3", ".wad", ".zip"}


@dataclasses.dataclass(frozen=True)
class GroupDefinition:
    id: str
    display_name: str
    sort_order: int


@dataclasses.dataclass(frozen=True)
class GroupRule:
    group_id: str
    content_kinds: tuple[str, ...]
    terms: tuple[str, ...]


GROUP_DEFINITIONS: tuple[GroupDefinition, ...] = (
    GroupDefinition("brutal-doom-forks", "Brutal Doom forks", 10),
    GroupDefinition("weapon-mods", "weapon mods", 20),
    GroupDefinition("total-conversions", "total conversions", 30),
    GroupDefinition("master-levels", "Master Levels", 40),
    GroupDefinition("map-packs", "map packs", 50),
    GroupDefinition("mutators", "mutators", 60),
    GroupDefinition("textures", "textures", 70),
    GroupDefinition("visors", "visors", 80),
    GroupDefinition("music", "music", 90),
    GroupDefinition("other", "Other", 10_000),
)

GROUPS_BY_ID = {group.id: group for group in GROUP_DEFINITIONS}

# Ordered from most specific to broadest. The explicit metadata pass uses the
# same rules before the path/name passes so future metadata fields can override
# ambiguous filenames without changing rendering code.
GROUP_RULES: tuple[GroupRule, ...] = (
    GroupRule("brutal-doom-forks", ("mod", "preset"), ("brutal doom", "project brutality", "brutality")),
    GroupRule("weapon-mods", ("mod", "preset"), ("weapon", "weapons", "arsenal", "armory", "gun")),
    GroupRule("total-conversions", ("mod", "preset"), ("total conversion", "total-conversion", "tc", "aliens", "batman")),
    GroupRule("master-levels", ("map_pack",), ("master levels", "masterlevels", "master-levels", "master_levels")),
    GroupRule("map-packs", ("map_pack", "preset"), ("map pack", "mappack", "maps", "levels", "megawad", "episode", "dtwid", "sigil")),
    GroupRule("mutators", ("mod",), ("mutator", "mutators", "randomizer", "monsters only", "gameplay")),
    GroupRule("textures", ("mod",), ("texture", "textures", "brightmap", "brightmaps", "voxel", "voxels", "neural", "upscale")),
    GroupRule("visors", ("mod",), ("visor", "visors", "hud", "hud mod", "mini hud", "heads up", "crosshair")),
    GroupRule("music", ("mod",), ("music", "soundtrack", "midi", "midi pack", "ost")),
)

# Terms that also occur inside ordinary words (Watchtower, ghostly, Hudson,
# burgundy, advisor, ...): every term of three letters or fewer, plus "visor"
# and "midi". They match only as whole words; glued compounds such as "hudmods"
# match through the multi-word terms above.
WHOLE_WORD_TERMS = frozenset({"tc", "ost", "hud", "gun", "visor", "visors", "midi"})

# Word boundaries inside a name: camel case ("LiteHUD"), an acronym before a
# word ("HUDLite"), and letters next to digits or a version ("OSTv2", "D2OST").
_GLUED_WORD_BOUNDARY = re.compile(
    r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z]{2})|(?<=[A-Za-z])(?=[vV]?[0-9])|(?<=[0-9])(?=[A-Za-z])"
)


def serialize_content_groups(groups: Iterable[ContentGroup]) -> list[dict[str, object]]:
    return [group.as_json_object() for group in groups]


def serialize_content_group_sections(sections: Mapping[str, Iterable[ContentGroup]]) -> dict[str, list[dict[str, object]]]:
    return {section: serialize_content_groups(groups) for section, groups in sections.items()}


def content_group_document(dirs: Dirs, content_groups: Mapping[str, list[dict[str, object]]]) -> dict[str, object]:
    return {
        "schema": CONTENT_GROUP_SCHEMA,
        "root": str(dirs.root),
        "content_groups": content_groups,
    }


def build_content_groups(items: Iterable[ContentItem], root: Path) -> list[ContentGroup]:
    grouped: dict[str, list[ContentItem]] = defaultdict(list)
    for item in items:
        grouped[infer_group_id(item, root)].append(item)

    groups: list[ContentGroup] = []
    for group_id, items_for_group in grouped.items():
        definition = GROUPS_BY_ID[group_id]
        groups.append(
            ContentGroup(
                id=definition.id,
                display_name=definition.display_name,
                sort_order=definition.sort_order,
                items=tuple(sorted(items_for_group, key=_item_sort_key)),
            )
        )
    return sorted(groups, key=lambda group: (group.sort_order, group.display_name.casefold(), group.id))


def infer_group_id(item: ContentItem, root: Path) -> str:
    if (explicit_id := item.metadata.get("group_id")) in GROUPS_BY_ID:
        return str(explicit_id)

    explicit_values = [
        item.metadata.get("group", ""),
        item.metadata.get("category", ""),
        item.metadata.get("name", ""),
        item.metadata.get("source_title", ""),
    ]
    if group_id := _match_rules(item.kind, explicit_values):
        return group_id

    path_values = _path_group_values(item.path, root)
    if group_id := _match_rules(item.kind, path_values):
        return group_id

    name_values = [item.display_name, item.path.name if item.path else ""]
    return _match_rules(item.kind, name_values) or "other"


def build_installed_content_groups(dirs: Dirs, manifest: PresetManifest | None) -> dict[str, list[ContentGroup]]:
    pwad_display_name_overrides = _pwad_display_name_overrides(dirs, manifest)
    return {
        "presets": build_content_groups(_preset_items(manifest), dirs.root),
        "map_packs": build_content_groups(
            _file_items(
                dirs.pwads,
                "map_pack",
                dirs.root,
                display_name_overrides=pwad_display_name_overrides,
                pwads_dir=dirs.pwads,
            ),
            dirs.root,
        ),
        "mods": build_content_groups(_mod_items(dirs), dirs.root),
    }


def content_groups_from_manifest(dirs: Dirs, manifest: PresetManifest | None) -> dict[str, list[dict[str, object]]]:
    return serialize_content_group_sections(build_installed_content_groups(dirs, manifest))


def _preset_items(manifest: PresetManifest | None) -> list[ContentItem]:
    if manifest is None:
        return []
    items: list[ContentItem] = []
    for preset in manifest.presets:
        metadata = {
            "category": preset.category,
            "engine": preset.engine,
        }
        items.append(
            ContentItem(
                id=f"preset:{_slug_id(preset.name)}",
                display_name=preset.name,
                kind="preset",
                path=preset.launcher,
                metadata={key: value for key, value in metadata.items() if value},
            )
        )
    return items


def _file_items(
    directory: Path,
    kind: str,
    root: Path,
    *,
    display_name_overrides: Mapping[str, str] | None = None,
    pwads_dir: Path | None = None,
) -> list[ContentItem]:
    if not directory.exists():
        return []
    items: list[ContentItem] = []
    for path in sorted((p for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in CONTENT_SUFFIXES), key=_path_sort_key):
        items.append(
            ContentItem(
                id=f"{kind}:{_stable_path_id(path, root)}",
                display_name=_display_name(path, kind, root, display_name_overrides or {}, pwads_dir),
                kind=kind,
                path=path,
            )
        )
    return items


def _mod_items(dirs: Dirs) -> list[ContentItem]:
    items = _file_items(dirs.mods, "mod", dirs.root)
    metadata_by_path = _managed_mod_metadata_by_path(dirs)
    enriched: list[ContentItem] = []
    for item in items:
        metadata = dict(item.metadata)
        if item.path and item.path in metadata_by_path:
            metadata.update(metadata_by_path[item.path])
        enriched.append(
            ContentItem(
                id=item.id,
                display_name=item.display_name,
                kind=item.kind,
                path=item.path,
                metadata=metadata,
                selectable=item.selectable,
            )
        )
    return enriched


def _managed_mod_metadata_by_path(dirs: Dirs) -> dict[Path, dict[str, str]]:
    metadata: dict[Path, dict[str, str]] = {}
    for mod, directory in [(BRUTAL_DOOM_MOD, dirs.brutal), (PROJECT_BRUTALITY_MOD, dirs.project_brutality)]:
        metadata_path = mod.metadata_path(directory)
        if not metadata_path.exists():
            continue
        try:
            raw = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(raw, dict):
            continue
        installed = Path(str(raw.get("installed", mod.alias_path(directory))))
        metadata[installed] = {str(key): str(value) for key, value in raw.items() if isinstance(value, str)}
    return metadata


def _pwad_display_name_overrides(dirs: Dirs, manifest: PresetManifest | None) -> dict[str, str]:
    overrides: dict[str, str] = {}
    if manifest is not None:
        overrides.update(_display_name_mapping(manifest.pwad_display_names))
        overrides.update(_display_name_mapping(manifest.wad_display_names))
    overrides.update(_display_name_mapping(_read_json_object(dirs.doomrunner_config / PWAD_DISPLAY_NAME_OVERRIDES_FILE)))
    return overrides


def _read_json_object(path: Path) -> Mapping[str, object]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _display_name_mapping(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    value_mapping = cast(Mapping[str, object], value)
    source: object = value_mapping.get("display_names")
    if source is None:
        source = value_mapping
    if not isinstance(source, dict):
        return {}
    return {str(key): str(display_name).strip() for key, display_name in source.items() if str(display_name).strip()}


def _match_rules(kind: str, values: Iterable[str]) -> str:
    texts = [value for value in values if value]
    for rule in GROUP_RULES:
        if kind not in rule.content_kinds:
            continue
        if any(_contains_term(text, term) for text in texts for term in rule.terms):
            return rule.group_id
    return ""


def _path_group_values(path: Path | None, root: Path) -> list[str]:
    # Only folders inside the managed folder describe the content; the folders
    # above it (such as the user's home) must not change the group.
    if path is None or not path.is_relative_to(root):
        return []
    return [str(part) for part in path.relative_to(root).parts[:-1]]


def _contains_term(text: str, term: str) -> bool:
    normalized_term = _normalize_text(term)
    if normalized_term in WHOLE_WORD_TERMS:
        # A whole word or its plural, in the name as written or split into words.
        word = re.compile(rf"\b{re.escape(normalized_term)}s?\b")
        return any(word.search(_normalize_text(value)) for value in (text, _GLUED_WORD_BOUNDARY.sub(" ", text)))
    # Other terms match anywhere, ignoring spaces, so "weaponmods" matches
    # "weapon" and "masterlevels" matches "master levels".
    return normalized_term.replace(" ", "") in _normalize_text(text).replace(" ", "")


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", value.casefold())).strip()


def _slug_id(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return slug or "item"


def _stable_path_id(path: Path, root: Path) -> str:
    try:
        relative = path.relative_to(root)
    except ValueError:
        relative = path
    return _slug_id(relative.as_posix())


def _display_name(
    path: Path,
    kind: str,
    root: Path,
    display_name_overrides: Mapping[str, str],
    pwads_dir: Path | None,
) -> str:
    if kind == "map_pack":
        return pwad_display_name(path, overrides=display_name_overrides, root=root, pwads_dir=pwads_dir)
    return path.stem.strip() or path.name


def _item_sort_key(item: ContentItem) -> tuple[str, str, str]:
    return (item.display_name.casefold(), str(item.path or "").casefold(), item.id)


def _path_sort_key(path: Path) -> str:
    return path.as_posix().casefold()
