"""In-memory test doubles for application ports."""
from __future__ import annotations

import datetime

FIXED_NOW = datetime.datetime(2026, 6, 12, 12, 0, 0, 123456)


class FakeClock:
    """Return a fixed moment so stamps and generated metadata are deterministic."""

    def __init__(self, moment: datetime.datetime = FIXED_NOW) -> None:
        self.moment = moment

    def now(self) -> datetime.datetime:
        return self.moment
