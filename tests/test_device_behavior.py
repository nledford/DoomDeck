from __future__ import annotations

from pathlib import Path

import pytest

from doomdeck.infrastructure import device


@pytest.mark.parametrize(
    ("vendor", "product", "mode"),
    [
        ("Valve", "Jupiter", "deck"),
        ("Valve", "Galileo", "deck"),
        ("ASUSTeK COMPUTER INC.", "ROG Ally RC71L", "handheld"),
        ("ASUSTeK COMPUTER INC.", "RC72LA", "handheld"),
        ("LENOVO", "83E1", "handheld"),
        ("LENOVO", "Legion Go 8APU1", "handheld"),
        ("Dell Inc.", "OptiPlex 7090", "unknown"),
        ("Valve", "Jupiter desktop", "unknown"),
        ("Other", "Jupiter", "unknown"),
        ("ASUSTeK COMPUTER INC.", "ROG Ally desktop", "unknown"),
        ("ASUSTeK COMPUTER INC.", "RC99ZZ", "unknown"),
        ("LENOVO", "Legion Go desktop", "unknown"),
    ],
)
def test_detect_device_from_dmi(tmp_path: Path, monkeypatch, vendor: str, product: str, mode: str) -> None:
    monkeypatch.setattr(device, "_DMI_DIR", tmp_path)
    (tmp_path / "sys_vendor").write_text(vendor + "\n", encoding="utf-8")
    (tmp_path / "product_name").write_text(product + "\n", encoding="utf-8")

    profile = device.detect_device()

    assert profile.mode == mode
    assert profile.deck is (mode == "deck")
    assert vendor in profile.evidence
    assert product in profile.evidence


def test_missing_dmi_is_unknown(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(device, "_DMI_DIR", tmp_path)
    assert device.detect_device().mode == "unknown"


def test_unreadable_dmi_is_unknown(monkeypatch) -> None:
    def unreadable(*args, **kwargs):
        raise PermissionError("DMI unavailable")

    monkeypatch.setattr(Path, "read_text", unreadable)
    profile = device.detect_device()
    assert profile.mode == "unknown"
    assert profile.evidence


@pytest.mark.parametrize("mode", ["deck", "handheld", "desktop"])
def test_explicit_selection_does_not_read_dmi(monkeypatch, mode: str) -> None:
    def unexpected_read(*args, **kwargs):
        pytest.fail("explicit selection must not probe DMI")

    monkeypatch.setattr(Path, "read_text", unexpected_read)
    profile = device.detect_device(mode)
    assert profile.mode == mode
    assert profile.deck is (mode == "deck")
    assert mode in profile.evidence


def test_invalid_selection_is_rejected() -> None:
    with pytest.raises(ValueError):
        device.detect_device("unknown")
