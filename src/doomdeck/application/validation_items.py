"""Validation report items and shared reading helpers."""
from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from doomdeck.domain.models import ValidationItem, ValidationLevel

VALIDATION_REPORT_TITLE = "Validation report"


def add_validation_item(items: list[ValidationItem], level: ValidationLevel | str, message: str) -> None:
    items.append(ValidationItem(ValidationLevel.from_value(level), message))


def validation_has_failures(items: Iterable[ValidationItem]) -> bool:
    return any(item.level == ValidationLevel.FAIL for item in items)


def format_validation_report(items: Iterable[ValidationItem]) -> str:
    lines = ["", VALIDATION_REPORT_TITLE, "=" * len(VALIDATION_REPORT_TITLE)]
    lines.extend(f"[{item.level.value}] {item.message}" for item in items)
    lines.append("")
    return "\n".join(lines)


def read_json_object_for_validation(
    items: list[ValidationItem],
    path: Path,
    label: str,
) -> dict[str, Any] | None:
    if not path.is_file():
        add_validation_item(items, "FAIL", f"{label} is not a file: {path}")
        return None
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        add_validation_item(items, "FAIL", f"{label} is invalid: {path}: {exc}")
        return None
    except (OSError, UnicodeError) as exc:
        add_validation_item(items, "FAIL", f"{label} could not be read: {path}: {exc}")
        return None
    if not isinstance(parsed, dict):
        add_validation_item(items, "FAIL", f"{label} must be an object: {path}")
        return None
    add_validation_item(items, "PASS", f"{label} is valid: {path}")
    return parsed
