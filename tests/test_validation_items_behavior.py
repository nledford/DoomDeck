from __future__ import annotations

import json
from pathlib import Path

import pytest

from doomdeck.application.validation_items import (
    add_validation_item,
    format_validation_report,
    read_json_object_for_validation,
    validation_has_failures,
)
from doomdeck.domain.models import ValidationItem, ValidationLevel

LABEL = "Example options JSON"


def test_an_empty_report_has_only_the_title() -> None:
    assert format_validation_report([]) == "\nValidation report\n=================\n"


def test_a_report_without_failures_has_no_failures() -> None:
    items: list[ValidationItem] = []
    add_validation_item(items, ValidationLevel.PASS, "Passed")
    add_validation_item(items, "WARN", "Warned")

    assert items == [ValidationItem(ValidationLevel.PASS, "Passed"), ValidationItem(ValidationLevel.WARN, "Warned")]
    assert not validation_has_failures(items)


def test_a_missing_json_file_is_reported_as_not_a_file(tmp_path: Path) -> None:
    path = tmp_path / "missing.json"
    items: list[ValidationItem] = []

    assert read_json_object_for_validation(items, path, LABEL) is None
    assert items == [ValidationItem(ValidationLevel.FAIL, f"{LABEL} is not a file: {path}")]


def test_invalid_json_is_reported_with_the_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_text("{not json", encoding="utf-8")
    items: list[ValidationItem] = []

    assert read_json_object_for_validation(items, path, LABEL) is None
    assert items == [
        ValidationItem(
            ValidationLevel.FAIL,
            f"{LABEL} is invalid: {path}: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)",
        )
    ]


def test_undecodable_json_is_reported_as_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_bytes(b"\xff\xfe")
    items: list[ValidationItem] = []

    assert read_json_object_for_validation(items, path, LABEL) is None
    assert len(items) == 1
    assert items[0].level == ValidationLevel.FAIL
    assert items[0].message.startswith(f"{LABEL} could not be read: {path}: 'utf-8' codec can't decode byte 0xff")


def test_json_that_is_not_an_object_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_text("[1, 2]", encoding="utf-8")
    items: list[ValidationItem] = []

    assert read_json_object_for_validation(items, path, LABEL) is None
    assert items == [ValidationItem(ValidationLevel.FAIL, f"{LABEL} must be an object: {path}")]


def test_a_json_object_is_returned_and_reported_valid(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_text(json.dumps({"name": "Doom"}), encoding="utf-8")
    items: list[ValidationItem] = []

    assert read_json_object_for_validation(items, path, LABEL) == {"name": "Doom"}
    assert items == [ValidationItem(ValidationLevel.PASS, f"{LABEL} is valid: {path}")]


@pytest.mark.usefixtures("gbk_default_encoding")
def test_json_with_non_ascii_text_is_read_as_utf8_under_a_multibyte_locale(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_text(json.dumps({"name": "Café"}, ensure_ascii=False), encoding="utf-8")
    items: list[ValidationItem] = []

    assert read_json_object_for_validation(items, path, LABEL) == {"name": "Café"}
