from __future__ import annotations

import re

from hypothesis import given
from hypothesis import strategies as st

from doomdeck.infrastructure.moddb import safe_download_name

URL_LIKE = st.one_of(
    st.text(),
    st.builds(
        lambda host, path, query: f"https://{host}/{path}{query}",
        st.sampled_from(["www.moddb.com", "github.com", "evil.example"]),
        st.text(),
        st.sampled_from(["", "?download=1", "?a=../../b", "/"]),
    ),
)
FALLBACKS = st.sampled_from(["brutal-doom.zip", "download.bin", "mod.pk3"])


@given(URL_LIKE, FALLBACKS)
def test_safe_download_name_is_a_plain_file_name(value: str, fallback: str) -> None:
    name = safe_download_name(value, fallback)

    assert name
    assert name not in {".", ".."}
    assert "/" not in name and "\\" not in name
    if name != fallback:
        assert re.fullmatch(r"[A-Za-z0-9._-]+", name)
        assert name[0] not in ".-" and name[-1] not in ".-"
