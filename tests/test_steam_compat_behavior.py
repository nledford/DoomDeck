from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from typing import cast

import pytest

from doomdeck.domain.models import DoomDeckError
from doomdeck.domain.steam import compat_mapping_key
from doomdeck.infrastructure.steam_compat import (
    TextVDFObject,
    dumps_text_vdf,
    load_text_vdf,
    loads_text_vdf,
    set_compat_tool_mapping,
)


def test_text_vdf_round_trips_nested_key_values() -> None:
    data = cast(
        TextVDFObject,
        OrderedDict(
            {
                "UserLocalConfigStore": OrderedDict(
                    {
                        "Software": OrderedDict(
                            {
                                "Valve": OrderedDict(
                                    {
                                        "Steam": OrderedDict(
                                            {
                                                "CompatToolMapping": OrderedDict(
                                                    {
                                                        "123": OrderedDict(
                                                            {
                                                                "name": "proton_10",
                                                                "config": "",
                                                                "priority": "250",
                                                            }
                                                        )
                                                    }
                                                )
                                            }
                                        )
                                    }
                                )
                            }
                        )
                    }
                )
            }
        ),
    )

    assert loads_text_vdf(dumps_text_vdf(data)) == data


def test_text_vdf_keeps_quoted_braces_as_strings_in_a_localconfig() -> None:
    text = (
        '"UserLocalConfigStore"\n'
        "{\n"
        '\t"Software"\n'
        "\t{\n"
        '\t\t"Valve"\n'
        "\t\t{\n"
        '\t\t\t"Steam"\n'
        "\t\t\t{\n"
        '\t\t\t\t"apps"\n'
        "\t\t\t\t{\n"
        '\t\t\t\t\t"2280"\n'
        "\t\t\t\t\t{\n"
        '\t\t\t\t\t\t"LaunchOptions"\t\t"}"\n'
        '\t\t\t\t\t\t"{"\t\t"1"\n'
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )

    root = loads_text_vdf(text)

    user_store = cast(TextVDFObject, root["UserLocalConfigStore"])
    software = cast(TextVDFObject, user_store["Software"])
    steam = cast(TextVDFObject, cast(TextVDFObject, software["Valve"])["Steam"])
    app = cast(TextVDFObject, cast(TextVDFObject, steam["apps"])["2280"])
    assert app == OrderedDict({"LaunchOptions": "}", "{": "1"})
    assert dumps_text_vdf(root) == text


def test_load_text_vdf_keeps_carriage_returns_inside_quoted_values(tmp_path: Path) -> None:
    path = tmp_path / "localconfig.vdf"
    path.write_bytes(
        b'"UserLocalConfigStore"\r\n'
        b"{\r\n"
        b'\t"friends"\r\n'
        b"\t{\r\n"
        b'\t\t"PersonaName"\t\t"Doomguy"\r\n'
        b'\t\t"Note"\t\t"first line\r\nsecond line\rthird line"\r\n'
        b"\t}\r\n"
        b"}\r\n"
    )

    root = load_text_vdf(path)

    friends = cast(TextVDFObject, cast(TextVDFObject, root["UserLocalConfigStore"])["friends"])
    assert friends == OrderedDict({"PersonaName": "Doomguy", "Note": "first line\r\nsecond line\rthird line"})


def test_text_vdf_parser_rejects_malformed_input() -> None:
    with pytest.raises(DoomDeckError, match="Could not parse Steam text VDF"):
        loads_text_vdf('"UserLocalConfigStore" { "Software"')


def test_compat_mapping_key_uses_unsigned_shortcut_appid() -> None:
    assert compat_mapping_key(-1) == "4294967295"
    assert compat_mapping_key(42) == "42"


def test_set_compat_tool_mapping_creates_nested_steam_mapping() -> None:
    root: OrderedDict[str, object] = OrderedDict({"UserLocalConfigStore": OrderedDict()})

    set_compat_tool_mapping(root, appid=-1, compat_tool="proton_10")

    user_store = cast(TextVDFObject, root["UserLocalConfigStore"])
    software = cast(TextVDFObject, user_store["Software"])
    valve = cast(TextVDFObject, software["Valve"])
    steam = cast(TextVDFObject, valve["Steam"])
    mapping = cast(TextVDFObject, steam["CompatToolMapping"])
    assert mapping["4294967295"] == OrderedDict(
        {
            "name": "proton_10",
            "config": "",
            "priority": "250",
        }
    )
