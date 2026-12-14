from __future__ import annotations

import logging
import tempfile
from collections import OrderedDict
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from doomdeck.infrastructure.binary_vdf import (
    BKV_FLOAT32,
    BKV_INT32,
    BKV_OBJECT,
    BKV_STRING,
    BKV_UINT64,
    BinaryVDF,
    BKVValue,
)
from doomdeck.infrastructure.files import atomic_write_text
from doomdeck.infrastructure.steam_compat import (
    TextVDFObject,
    dumps_text_vdf,
    load_text_vdf,
    loads_text_vdf,
)

# Binary VDF strings are NUL-terminated UTF-8, so they cannot contain NUL or lone surrogates.
CSTRING = st.text(st.characters(blacklist_categories=("Cs",), blacklist_characters="\x00"), max_size=12)
# Text VDF strings are UTF-8 and may contain any other character; quotes and backslashes are escaped.
# A quoted string that is exactly a brace is excluded; see the xfail case below.
VDF_TEXT = st.text(st.characters(blacklist_categories=("Cs",)), max_size=12).filter(lambda text: text not in {"{", "}"})


def _ordered_dicts(keys: st.SearchStrategy[str], values: st.SearchStrategy) -> st.SearchStrategy:
    return st.lists(st.tuples(keys, values), max_size=4, unique_by=lambda item: item[0]).map(OrderedDict)


BKV_SCALARS = st.one_of(
    CSTRING.map(lambda text: BKVValue(BKV_STRING, text)),
    st.integers(-(2**31), 2**31 - 1).map(lambda number: BKVValue(BKV_INT32, number)),
    st.floats(width=32, allow_nan=False).map(lambda number: BKVValue(BKV_FLOAT32, number)),
    st.integers(0, 2**64 - 1).map(lambda number: BKVValue(BKV_UINT64, number)),
)
BKV_VALUES = st.recursive(
    BKV_SCALARS,
    lambda children: _ordered_dicts(CSTRING, children).map(lambda obj: BKVValue(BKV_OBJECT, obj)),
    max_leaves=12,
)
BKV_ROOTS = _ordered_dicts(CSTRING, BKV_VALUES)

TEXT_VDF_ROOTS = st.recursive(
    _ordered_dicts(VDF_TEXT, VDF_TEXT),
    lambda children: _ordered_dicts(VDF_TEXT, st.one_of(VDF_TEXT, children)),
    max_leaves=12,
)


@given(BKV_ROOTS)
def test_binary_vdf_round_trips_nested_objects(root: OrderedDict[str, BKVValue]) -> None:
    assert BinaryVDF.loads(BinaryVDF.dumps(root)) == root


@given(TEXT_VDF_ROOTS)
def test_text_vdf_round_trips_nested_string_maps(root: OrderedDict[str, object]) -> None:
    assert loads_text_vdf(dumps_text_vdf(root)) == root


@given(TEXT_VDF_ROOTS.filter(bool).filter(lambda root: "\r" not in dumps_text_vdf(root)))
def test_text_vdf_written_file_loads_back_unchanged(root: OrderedDict[str, object]) -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "localconfig.vdf"
        atomic_write_text(path, dumps_text_vdf(root), dry_run=False, logger=logging.getLogger(__name__))

        assert load_text_vdf(path) == root


@pytest.mark.xfail(
    strict=True,
    reason=(
        "load_text_vdf reads with universal newlines, so a carriage return inside a quoted "
        "value becomes a line feed (src/doomdeck/infrastructure/steam_compat.py:37)"
    ),
)
def test_text_vdf_file_preserves_carriage_return_in_values(tmp_path: Path) -> None:
    root: TextVDFObject = OrderedDict({"UserLocalConfigStore": OrderedDict({"note": "line one\r\nline two"})})
    path = tmp_path / "localconfig.vdf"
    atomic_write_text(path, dumps_text_vdf(root), dry_run=False, logger=logging.getLogger(__name__))

    assert load_text_vdf(path) == root


@pytest.mark.xfail(
    strict=True,
    reason=(
        "the tokenizer yields quoted strings and structural braces as the same plain strings, so a "
        'quoted "{" or "}" key or value is parsed as a brace (src/doomdeck/infrastructure/steam_compat.py:66-122)'
    ),
)
@pytest.mark.parametrize("text", ["{", "}"])
@pytest.mark.parametrize("as_key", [True, False])
def test_text_vdf_round_trips_a_quoted_brace(text: str, as_key: bool) -> None:
    root: TextVDFObject = OrderedDict({text: "value"} if as_key else {"key": text})

    assert loads_text_vdf(dumps_text_vdf(root)) == root
