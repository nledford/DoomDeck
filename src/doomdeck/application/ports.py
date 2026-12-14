"""Ports the application layer calls.

Infrastructure adapters satisfy these protocols structurally and never import this
module. The CLI composition root builds the adapters and passes them to use cases.
"""
from __future__ import annotations

import datetime
from typing import Protocol


class Clock(Protocol):
    """Source of the current local time for stamps and generated metadata."""

    def now(self) -> datetime.datetime: ...
