from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from doomdeck.application.doomrunner import doomrunner_options_paths
from doomdeck.application.doomrunner_validation import (
    inspect_doomrunner_options,
    validate_doomrunner_live_options,
    validate_doomrunner_options_path,
)
from doomdeck.domain.doomrunner import DOOMRUNNER_ENGINE_ID
from doomdeck.domain.models import ValidationItem, ValidationLevel
from doomdeck.domain.paths import build_dirs
from doomdeck.domain.proton import proton_windows_path

PASS, WARN, FAIL = ValidationLevel.PASS, ValidationLevel.WARN, ValidationLevel.FAIL


class Files:
    def __init__(self, root: Path) -> None:
        self.engine = root / "uzdoom.exe"
        self.iwad = root / "DOOM2.WAD"
        self.config = root / "uzdoom.ini"
        self.autoexec = root / "autoexec.cfg"
        self.mod = root / "mod.pk3"
        self.missing = root / "missing.pk3"
        for path in (self.engine, self.iwad, self.config, self.autoexec, self.mod):
            path.write_text("", encoding="utf-8")

    def args(self) -> str:
        return f'-config "{proton_windows_path(self.config)}" +exec "{proton_windows_path(self.autoexec)}"'

    def preset(self, name: str = "Doom II", **overrides: Any) -> dict[str, Any]:
        preset: dict[str, Any] = {
            "name": name,
            "selected_engine": DOOMRUNNER_ENGINE_ID,
            "selected_IWAD": proton_windows_path(self.iwad),
            "mods": [{"path": proton_windows_path(self.mod), "checked": True}],
            "additional_args": self.args(),
        }
        preset.update(overrides)
        return preset

    def options(self, *presets: object, **overrides: Any) -> dict[str, Any]:
        options: dict[str, Any] = {
            "engines": {"engine_list": [{"id": DOOMRUNNER_ENGINE_ID, "path": proton_windows_path(self.engine)}]},
            "IWADs": {"IWAD_list": [{"path": proton_windows_path(self.iwad)}]},
            "presets": list(presets) if presets else [self.preset()],
            "video_options": {"resolution_x": 1280, "resolution_y": 800},
        }
        options.update(overrides)
        return options


@pytest.fixture
def files(tmp_path: Path) -> Files:
    return Files(tmp_path)


def test_options_using_linux_paths_resolve_too(files: Files) -> None:
    options = {
        "engines": {"engine_list": [{"id": DOOMRUNNER_ENGINE_ID, "path": str(files.engine)}]},
        "IWADs": {"IWAD_list": [{"path": str(files.iwad)}]},
        "presets": [files.preset(selected_IWAD=str(files.iwad), mods=[{"path": str(files.mod)}])],
        "video_options": {"resolution_x": 0, "resolution_y": 0, "monitor_idx": 0},
    }

    inspection = inspect_doomrunner_options(options)

    assert inspection.engine_ok
    assert inspection.iwad_ok
    assert inspection.launchable_preset_ok
    assert inspection.resolved_preset_names == ("Doom II",)
    assert inspection.steam_deck_resolution_ok


@pytest.mark.parametrize(
    "engine_list",
    [
        ["not-an-engine"],
        [{"path": "ENGINE"}],
        [{"id": "", "path": "ENGINE"}],
        [{"id": DOOMRUNNER_ENGINE_ID, "path": "MISSING"}],
        [{"id": "other-engine", "path": "ENGINE"}],
    ],
)
def test_an_engine_that_is_not_usable_fails_the_engine_check(files: Files, engine_list: list[Any]) -> None:
    resolved = [
        {key: (proton_windows_path(files.engine) if value == "ENGINE" else proton_windows_path(files.missing) if value == "MISSING" else value) for key, value in entry.items()}
        if isinstance(entry, dict)
        else entry
        for entry in engine_list
    ]

    inspection = inspect_doomrunner_options(files.options(engines={"engine_list": resolved}))

    assert not inspection.engine_ok
    assert inspection.resolved_preset_names == ()


@pytest.mark.parametrize("engines", [["not-a-section"], {"engine_list": {"id": DOOMRUNNER_ENGINE_ID}}, {"engine_list": 5}])
def test_a_malformed_engine_section_has_no_engines(files: Files, engines: Any) -> None:
    assert not inspect_doomrunner_options(files.options(engines=engines)).engine_ok


def test_a_matching_engine_after_other_entries_is_found(files: Files) -> None:
    engine_list = ["junk", {"id": "other", "path": proton_windows_path(files.engine)}, {"id": DOOMRUNNER_ENGINE_ID, "path": proton_windows_path(files.engine)}]

    assert inspect_doomrunner_options(files.options(engines={"engine_list": engine_list})).engine_ok


@pytest.mark.parametrize("iwad_list", [["not-an-iwad"], [{}], [{"path": ""}], [{"path": "MISSING"}]])
def test_iwad_entries_without_an_existing_file_fail_the_iwad_check(files: Files, iwad_list: list[Any]) -> None:
    resolved = [
        {"path": proton_windows_path(files.missing)} if entry == {"path": "MISSING"} else entry
        for entry in iwad_list
    ]

    assert not inspect_doomrunner_options(files.options(IWADs={"IWAD_list": resolved})).iwad_ok


def test_one_existing_iwad_among_others_passes_the_iwad_check(files: Files) -> None:
    iwad_list = [{"path": proton_windows_path(files.missing)}, {"path": proton_windows_path(files.iwad)}]

    assert inspect_doomrunner_options(files.options(IWADs={"IWAD_list": iwad_list})).iwad_ok


@pytest.mark.parametrize(
    "preset_overrides",
    [{"selected_engine": "other-engine"}, {"selected_IWAD": ""}, {"selected_IWAD": None}],
)
def test_a_preset_without_the_engine_or_an_iwad_is_not_launchable(files: Files, preset_overrides: dict[str, Any]) -> None:
    inspection = inspect_doomrunner_options(files.options(files.preset(**preset_overrides)))

    assert not inspection.launchable_preset_ok


def test_one_launchable_preset_among_others_is_enough(files: Files) -> None:
    inspection = inspect_doomrunner_options(files.options("not-a-preset", files.preset(selected_engine="other"), files.preset()))

    assert inspection.launchable_preset_ok
    assert inspection.resolved_preset_names == ("Doom II",)


def test_a_preset_selecting_a_missing_iwad_does_not_resolve(files: Files) -> None:
    preset = files.preset(selected_IWAD=proton_windows_path(files.missing))

    inspection = inspect_doomrunner_options(files.options(preset))

    assert inspection.launchable_preset_ok
    assert inspection.resolved_preset_names == ()


@pytest.mark.parametrize(
    "unresolved",
    [
        {"selected_IWAD": "MISSING"},
        {"mods": [{"path": "MISSING"}]},
        {"additional_args": ""},
    ],
)
def test_a_preset_that_does_not_resolve_does_not_hide_later_presets(files: Files, unresolved: dict[str, Any]) -> None:
    missing = proton_windows_path(files.missing)
    overrides = {
        key: ([{"path": missing}] if key == "mods" else missing if value == "MISSING" else value)
        for key, value in unresolved.items()
    }

    inspection = inspect_doomrunner_options(files.options(files.preset("Broken", **overrides), files.preset("Doom II")))

    assert inspection.resolved_preset_names == ("Doom II",)


def test_a_preset_without_an_engine_does_not_pick_an_engine_by_a_placeholder_id(files: Files) -> None:
    engine_list = [{"id": engine_id, "path": proton_windows_path(files.engine)} for engine_id in ("None", "XXXX", DOOMRUNNER_ENGINE_ID)]
    preset = {key: value for key, value in files.preset().items() if key != "selected_engine"}

    inspection = inspect_doomrunner_options(files.options(preset, engines={"engine_list": engine_list}))

    assert inspection.resolved_preset_names == ()


def test_a_preset_missing_its_engine_does_not_resolve(files: Files) -> None:
    preset = {key: value for key, value in files.preset().items() if key != "selected_engine"}

    assert inspect_doomrunner_options(files.options(preset)).resolved_preset_names == ()


@pytest.mark.parametrize(
    ("mods", "resolves"),
    [
        ([{"path": "MISSING"}], False),
        ([{"path": "MISSING", "checked": True}], False),
        ([{"path": "MISSING", "checked": False}], True),
        (["not-a-mod", {"path": "MOD"}], True),
        ("not-a-list", True),
        ([], True),
    ],
)
def test_only_checked_mods_must_exist_for_a_preset_to_resolve(files: Files, mods: Any, resolves: bool) -> None:
    if isinstance(mods, list):
        mods = [
            {**mod, "path": proton_windows_path(files.missing if mod["path"] == "MISSING" else files.mod)}
            if isinstance(mod, dict) and "path" in mod
            else mod
            for mod in mods
        ]

    inspection = inspect_doomrunner_options(files.options(files.preset(mods=mods)))

    assert inspection.resolved_preset_names == (("Doom II",) if resolves else ())


def test_a_preset_without_mods_resolves(files: Files) -> None:
    preset = {key: value for key, value in files.preset().items() if key != "mods"}

    assert inspect_doomrunner_options(files.options(preset)).resolved_preset_names == ("Doom II",)


@pytest.mark.parametrize(
    "additional_args",
    [
        "",
        "-config",
        '-config "{config}"',
        '+exec "{autoexec}"',
        '-config "{config}" +exec',
        '-config "{missing}" +exec "{autoexec}"',
        '-config "{config}" +exec "{missing}"',
        '-config "{config}" +exec "{autoexec}',
    ],
)
def test_additional_args_must_name_an_existing_config_and_autoexec(files: Files, additional_args: str) -> None:
    args = additional_args.format(
        config=proton_windows_path(files.config),
        autoexec=proton_windows_path(files.autoexec),
        missing=proton_windows_path(files.missing),
    )

    assert inspect_doomrunner_options(files.options(files.preset(additional_args=args))).resolved_preset_names == ()


def test_a_preset_without_additional_args_does_not_resolve(files: Files) -> None:
    preset = {key: value for key, value in files.preset().items() if key != "additional_args"}

    assert inspect_doomrunner_options(files.options(preset)).resolved_preset_names == ()


def test_additional_args_in_either_order_resolve(files: Files) -> None:
    args = f'-skill 3 +exec "{proton_windows_path(files.autoexec)}" -config "{proton_windows_path(files.config)}"'

    assert inspect_doomrunner_options(files.options(files.preset(additional_args=args))).resolved_preset_names == ("Doom II",)


def test_resolved_preset_names_are_trimmed_and_unnamed_presets_are_marked(files: Files) -> None:
    unnamed = {key: value for key, value in files.preset().items() if key != "name"}

    inspection = inspect_doomrunner_options(files.options(files.preset("  Doom II  "), files.preset("   "), unnamed))

    assert inspection.resolved_preset_names == ("Doom II", "<unnamed>", "<unnamed>")


@pytest.mark.parametrize(
    ("video_options", "ok"),
    [
        ({"resolution_x": 0, "resolution_y": 0}, True),
        ({"resolution_x": -1, "resolution_y": 800}, False),
        ({"resolution_x": 1280, "resolution_y": -1}, False),
        ({"resolution_x": True, "resolution_y": 800}, False),
        ({"resolution_x": 1280, "resolution_y": 800.0}, False),
        ({"resolution_x": 1280}, False),
        ({"resolution_y": 800}, False),
        ({"resolution_x": 1280, "resolution_y": 800, "monitor_idx": 0}, True),
        ({"resolution_x": 1280, "resolution_y": 800, "monitor_idx": True}, False),
        ({"resolution_x": 1280, "resolution_y": 800, "monitor_idx": -1}, False),
        ("not-a-section", False),
    ],
)
def test_resolution_settings_must_be_non_negative_integers(files: Files, video_options: Any, ok: bool) -> None:
    assert inspect_doomrunner_options(files.options(video_options=video_options)).steam_deck_resolution_ok is ok


def test_missing_video_options_fail_the_resolution_check(files: Files) -> None:
    options = {key: value for key, value in files.options().items() if key != "video_options"}

    assert not inspect_doomrunner_options(options).steam_deck_resolution_ok


EMPTY_PATH_BUG = (
    "An entry without a path resolves to Path(''), the current directory, which always exists, "
    "so the missing path counts as an existing file"
)


@pytest.mark.xfail(strict=True, reason=EMPTY_PATH_BUG)
def test_an_engine_without_a_path_is_not_usable(files: Files) -> None:
    inspection = inspect_doomrunner_options(files.options(engines={"engine_list": [{"id": DOOMRUNNER_ENGINE_ID}]}))

    assert not inspection.engine_ok


@pytest.mark.xfail(strict=True, reason=EMPTY_PATH_BUG)
def test_a_preset_without_a_selected_iwad_does_not_resolve(files: Files) -> None:
    preset = {key: value for key, value in files.preset().items() if key != "selected_IWAD"}

    assert inspect_doomrunner_options(files.options(preset)).resolved_preset_names == ()


@pytest.mark.xfail(strict=True, reason=EMPTY_PATH_BUG)
def test_a_checked_mod_without_a_path_does_not_resolve(files: Files) -> None:
    preset = files.preset(mods=[{"checked": True}])

    assert inspect_doomrunner_options(files.options(preset)).resolved_preset_names == ()


def test_missing_sections_fail_every_check() -> None:
    inspection = inspect_doomrunner_options({})

    assert (inspection.engine_ok, inspection.iwad_ok, inspection.launchable_preset_ok, inspection.resolved_preset_names) == (False, False, False, ())


def write_options(path: Path, options: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(options), encoding="utf-8")
    return path


def test_valid_options_pass_every_check(tmp_path: Path, files: Files) -> None:
    path = write_options(tmp_path / "prefix" / "options.json", files.options(files.preset("Doom II"), files.preset("Brutal Doom")))
    items: list[ValidationItem] = []

    validate_doomrunner_options_path(items, build_dirs(tmp_path / "Doom"), path, "Example", missing_level="WARN", deck=True)

    assert items == [
        ValidationItem(PASS, f"Example options JSON is valid: {path}"),
        ValidationItem(PASS, f"Example config has usable UZDoom engine: {path}"),
        ValidationItem(PASS, f"Example config has IWAD entries: {path}"),
        ValidationItem(PASS, f"Example config has launchable presets: {path}"),
        ValidationItem(PASS, "Example config resolves UZDoom launch paths for presets: Doom II, Brutal Doom"),
        ValidationItem(PASS, f"Example config uses Steam Deck resolution: {path}"),
    ]


def test_unusable_options_fail_every_check(tmp_path: Path) -> None:
    path = write_options(tmp_path / "options.json", {"video_options": {"resolution_x": -1, "resolution_y": 0}})
    items: list[ValidationItem] = []

    validate_doomrunner_options_path(items, build_dirs(tmp_path / "Doom"), path, "Example", missing_level="WARN", deck=False)

    assert items == [
        ValidationItem(PASS, f"Example options JSON is valid: {path}"),
        ValidationItem(FAIL, f"Example config has usable UZDoom engine: {path}"),
        ValidationItem(FAIL, f"Example config has IWAD entries: {path}"),
        ValidationItem(FAIL, f"Example config has launchable presets: {path}"),
        ValidationItem(FAIL, f"Example config resolves UZDoom launch paths for presets: {path}"),
        ValidationItem(FAIL, f"Example config uses valid resolution settings: {path}"),
    ]


def test_unreadable_options_stop_after_the_read_failure(tmp_path: Path) -> None:
    path = write_options(tmp_path / "options.json", ["not", "an", "object"])
    items: list[ValidationItem] = []

    validate_doomrunner_options_path(items, build_dirs(tmp_path / "Doom"), path, "Example", missing_level="WARN", deck=True)

    assert items == [ValidationItem(FAIL, f"Example options JSON must be an object: {path}")]


@pytest.mark.parametrize("missing_level", [WARN, "FAIL"])
def test_missing_options_use_the_given_level(tmp_path: Path, missing_level: ValidationLevel | str) -> None:
    path = tmp_path / "options.json"
    items: list[ValidationItem] = []

    validate_doomrunner_options_path(items, build_dirs(tmp_path / "Doom"), path, "Example", missing_level=missing_level, deck=True)

    assert items == [ValidationItem(ValidationLevel(missing_level), f"Example options missing: {path}")]


def test_generated_options_are_read_beside_doom_runner(tmp_path: Path, files: Files) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = write_options(doomrunner_options_paths(dirs)[0], files.options(video_options={"resolution_x": 0, "resolution_y": 0}))
    items: list[ValidationItem] = []

    validate_doomrunner_live_options(items, dirs, deck=False)

    assert items[0] == ValidationItem(PASS, f"Doom Runner generated options JSON is valid: {path}")
    assert items[-1] == ValidationItem(PASS, f"Doom Runner generated config uses valid resolution settings: {path}")


def test_generated_options_on_a_steam_deck_check_the_steam_deck_resolution(tmp_path: Path, files: Files) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    path = write_options(doomrunner_options_paths(dirs)[0], files.options())
    items: list[ValidationItem] = []

    validate_doomrunner_live_options(items, dirs, deck=True)

    assert items[-1] == ValidationItem(PASS, f"Doom Runner generated config uses Steam Deck resolution: {path}")


def test_missing_generated_options_fail(tmp_path: Path) -> None:
    dirs = build_dirs(tmp_path / "Doom")
    items: list[ValidationItem] = []

    validate_doomrunner_live_options(items, dirs, deck=True)

    assert items == [ValidationItem(FAIL, f"Doom Runner generated options missing: {doomrunner_options_paths(dirs)[0]}")]
