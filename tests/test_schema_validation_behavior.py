from __future__ import annotations

import pytest
from pydantic import BaseModel, StrictInt, model_validator

from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.schemas import validate_document


class _Point(BaseModel):
    x: StrictInt
    y: StrictInt

    @model_validator(mode="after")
    def _not_origin(self) -> _Point:
        if self.x == self.y == 0:
            raise ValueError("the origin is not allowed")
        return self


class _Shape(BaseModel):
    points: list[_Point]


def _error(schema: type[BaseModel], payload: object) -> str:
    with pytest.raises(DoomDeckError) as error:
        validate_document(schema, payload, "Bad shape")
    return str(error.value)


def test_valid_documents_are_returned_as_models() -> None:
    assert validate_document(_Shape, {"points": [{"x": 1, "y": 2}]}, "Bad shape") == _Shape(points=[_Point(x=1, y=2)])


def test_documents_must_be_objects() -> None:
    assert _error(_Shape, [{"points": []}]) == "Bad shape: input should be an object"


def test_every_problem_is_named_by_its_location() -> None:
    assert _error(_Shape, {"points": [{"x": "1"}, {"x": 0, "y": 0}]}) == (
        "Bad shape: points.0.x: Input should be a valid integer; points.0.y: Field required; "
        "points.1: Value error, the origin is not allowed"
    )


def test_a_whole_document_problem_has_no_location() -> None:
    assert _error(_Point, {"x": 0, "y": 0}) == "Bad shape: Value error, the origin is not allowed"
