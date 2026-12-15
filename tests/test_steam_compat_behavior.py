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


# Valve's tier1 CUtlBuffer C-string escape table (source-sdk-2013 src/tier1/utlbuffer.cpp).
@pytest.mark.parametrize(
    ("escaped", "char"),
    [
        ("\\n", "\n"),
        ("\\t", "\t"),
        ("\\\\", "\\"),
        ('\\"', '"'),
        ("\\r", "\r"),
        ("\\v", "\v"),
        ("\\b", "\b"),
        ("\\f", "\f"),
        ("\\a", "\a"),
        ("\\?", "?"),
        ("\\'", "'"),
    ],
)
def test_loads_text_vdf_translates_valve_escape_sequences(escaped: str, char: str) -> None:
    root = loads_text_vdf(f'"Note{escaped}"\t\t"before{escaped}after"\n')

    assert root == OrderedDict({f"Note{char}": f"before{char}after"})


def test_loads_text_vdf_keeps_the_character_after_an_unknown_escape() -> None:
    assert loads_text_vdf('"key"\t\t"\\q\\{"\n') == OrderedDict({"key": "q{"})


def test_text_vdf_keeps_steam_written_backslash_paths_byte_for_byte() -> None:
    # Steam writes Windows paths in appmanifest files with doubled backslashes (SteamRE/SteamKit#334).
    text = (
        '"InstallScripts"\n'
        "{\n"
        '\t"0"\t\t"_CommonRedist\\\\vcredist\\\\2010\\\\installscript.vdf"\n'
        '\t"1"\t\t"_CommonRedist\\\\DirectX\\\\Jun2010\\\\installscript.vdf"\n'
        "}\n"
    )

    root = loads_text_vdf(text)

    assert root == OrderedDict(
        {
            "InstallScripts": OrderedDict(
                {
                    "0": "_CommonRedist\\vcredist\\2010\\installscript.vdf",
                    "1": "_CommonRedist\\DirectX\\Jun2010\\installscript.vdf",
                }
            )
        }
    )
    assert dumps_text_vdf(root) == text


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
