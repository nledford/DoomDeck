"""Validation of JSON documents against Pydantic schemas, reported as DoomDeckError."""
from __future__ import annotations

from collections.abc import Mapping
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from doomdeck.domain.models import DoomDeckError

Document = TypeVar("Document", bound=BaseModel)


def format_validation_error(error: ValidationError) -> str:
    """Describe every problem in `error` as `location: message`, separated by semicolons."""
    formatted: list[str] = []
    for issue in error.errors():
        location = ".".join(str(part) for part in issue["loc"])
        # A validator's ValueError is shown as its own text, without pydantic's "Value error, " prefix.
        message = str(issue["ctx"]["error"]) if issue["type"] == "value_error" else str(issue["msg"])
        formatted.append(f"{location}: {message}" if location else message)
    return "; ".join(formatted)


def validate_document(schema: type[Document], payload: object, context: str) -> Document:
    """Validate a parsed JSON object, raising DoomDeckError("<context>: <problems>") when it does not fit."""
    if not isinstance(payload, Mapping):
        raise DoomDeckError(f"{context}: input should be an object")
    return validate_model(schema, payload, context)


def validate_model(schema: type[Document], payload: object, context: str) -> Document:
    """Validate `payload` with a schema that reports its own shape problems, formatting any other as DoomDeckError."""
    try:
        return schema.model_validate(payload)
    except ValidationError as exc:
        raise DoomDeckError(f"{context}: {format_validation_error(exc)}") from exc
