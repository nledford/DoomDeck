from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from doomdeck.application.graphics import load_graphics_state
from doomdeck.domain.models import DoomDeckError


def _graphics_document(**settings: object) -> dict[str, object]:
    return {
        "version": 1,
        "settings": {"preset": "custom", "width": 1920, "height": 1080, "fps": 60, "monitor": 1, **settings},
        "recommended": "balanced",
        "reason": "Conservative recommendation",
        "observations": ["GPU: Example"],
    }


def _write(tmp_path: Path, document: object) -> Path:
    path = tmp_path / "graphics.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_missing_graphics_file_has_no_saved_state(tmp_path: Path) -> None:
    assert load_graphics_state(tmp_path / "graphics.json") is None


def test_saved_graphics_state_is_read_back(tmp_path: Path) -> None:
    state = load_graphics_state(_write(tmp_path, {**_graphics_document(), "unknown": "ignored"}))

    assert state is not None
    settings = state.settings
    assert (settings.preset, settings.width, settings.height, settings.fps, settings.monitor) == ("custom", 1920, 1080, 60, 1)
    assert (state.recommended, state.reason, state.observations) == ("balanced", "Conservative recommendation", ("GPU: Example",))


@pytest.mark.parametrize(
    "settings",
    [
        {"width": None, "height": None, "fps": None, "monitor": 0},
        {"width": 1, "height": 1, "fps": 0},
        *({"preset": preset} for preset in ("deck", "balanced", "high")),
    ],
)
def test_saved_graphics_state_accepts_every_valid_boundary(tmp_path: Path, settings: dict[str, object]) -> None:
    state = load_graphics_state(_write(tmp_path, _graphics_document(**settings)))

    assert state is not None
    assert {key: getattr(state.settings, key) for key in settings} == settings


@pytest.mark.parametrize("recommended", ["deck", "balanced", "high"])
def test_saved_graphics_state_accepts_every_recommendation(tmp_path: Path, recommended: str) -> None:
    state = load_graphics_state(_write(tmp_path, {**_graphics_document(), "recommended": recommended}))

    assert state is not None
    assert state.recommended == recommended


INVALID_SETTINGS = [
    {"preset": "ultra"},
    {"preset": None},
    {"width": None},
    {"height": None},
    {"width": 0},
    {"height": 0},
    {"width": -1},
    {"width": True},
    {"width": 1920.0},
    {"height": "1080"},
    {"fps": -1},
    {"fps": True},
    {"fps": "60"},
    {"monitor": -1},
    {"monitor": None},
    {"monitor": True},
]


@pytest.mark.parametrize("settings", INVALID_SETTINGS, ids=[json.dumps(settings) for settings in INVALID_SETTINGS])
def test_saved_graphics_settings_out_of_range_are_rejected(tmp_path: Path, settings: dict[str, object]) -> None:
    path = _write(tmp_path, _graphics_document(**settings))

    with pytest.raises(DoomDeckError, match=f"^Invalid graphics settings: {re.escape(str(path))}: "):
        load_graphics_state(path)


INVALID_DOCUMENTS = [
    pytest.param({**_graphics_document(), "version": 2}, id="version-2"),
    pytest.param({key: value for key, value in _graphics_document().items() if key != "version"}, id="no-version"),
    pytest.param({**_graphics_document(), "settings": []}, id="settings-not-object"),
    pytest.param(
        {**_graphics_document(), "settings": {"preset": "deck", "width": None, "height": None, "fps": None}},
        id="settings-without-monitor",
    ),
    pytest.param({**_graphics_document(), "recommended": "custom"}, id="recommended-custom"),
    pytest.param({**_graphics_document(), "reason": 7}, id="reason-not-text"),
    pytest.param({key: value for key, value in _graphics_document().items() if key != "reason"}, id="no-reason"),
    pytest.param({**_graphics_document(), "observations": "GPU"}, id="observations-not-list"),
    pytest.param({**_graphics_document(), "observations": [7]}, id="observation-not-text"),
    pytest.param([_graphics_document()], id="not-object"),
]


@pytest.mark.parametrize("document", INVALID_DOCUMENTS)
def test_malformed_graphics_state_is_rejected(tmp_path: Path, document: object) -> None:
    path = _write(tmp_path, document)

    with pytest.raises(DoomDeckError, match=f"^Invalid graphics settings: {re.escape(str(path))}: "):
        load_graphics_state(path)


@pytest.mark.parametrize("content", [b"{", b"\xff\xfe"], ids=["invalid-json", "invalid-utf8"])
def test_unreadable_graphics_state_is_rejected(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "graphics.json"
    path.write_bytes(content)

    with pytest.raises(DoomDeckError, match=f"^Invalid graphics settings: {re.escape(str(path))}: "):
        load_graphics_state(path)


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        ({"preset": "custom", "width": None, "height": 1080, "fps": None, "monitor": 0}, "resolution requires both width and height"),
        ([], "Input should be an object"),
    ],
    ids=["half-resolution", "settings-not-object"],
)
def test_malformed_graphics_settings_are_described_plainly(tmp_path: Path, settings: object, problem: str) -> None:
    path = _write(tmp_path, {**_graphics_document(), "settings": settings})

    with pytest.raises(DoomDeckError) as error:
        load_graphics_state(path)

    assert str(error.value) == f"Invalid graphics settings: {path}: settings: {problem}"


@pytest.mark.usefixtures("ascii_locale")
def test_saved_graphics_state_is_read_as_utf8_under_any_locale(tmp_path: Path) -> None:
    path = tmp_path / "graphics.json"
    path.write_text(json.dumps({**_graphics_document(), "reason": "Écran détecté"}, ensure_ascii=False), encoding="utf-8")

    state = load_graphics_state(path)

    assert state is not None
    assert state.reason == "Écran détecté"
