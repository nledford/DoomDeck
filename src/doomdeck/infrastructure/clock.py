"""System clock adapter."""
from __future__ import annotations

import datetime


class SystemClock:
    """Read the local wall-clock time."""

    def now(self) -> datetime.datetime:
        return datetime.datetime.now()
