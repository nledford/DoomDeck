"""Device classification used when choosing configuration defaults."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictStr

DeviceMode = Literal["deck", "handheld", "desktop", "unknown"]


@dataclass(frozen=True)
class DeviceProfile:
    mode: DeviceMode
    evidence: str

    @property
    def deck(self) -> bool:
        return self.mode == "deck"


class DeviceProfileDocument(BaseModel):
    """device.json: the device profile DoomDeck saved on the last install."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    mode: DeviceMode
    evidence: StrictStr

    def to_profile(self) -> DeviceProfile:
        return DeviceProfile(mode=self.mode, evidence=self.evidence)
