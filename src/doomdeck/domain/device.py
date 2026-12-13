"""Device classification used when choosing configuration defaults."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


DeviceMode = Literal["deck", "handheld", "desktop", "unknown"]


@dataclass(frozen=True)
class DeviceProfile:
    mode: DeviceMode
    evidence: str

    @property
    def deck(self) -> bool:
        return self.mode == "deck"
