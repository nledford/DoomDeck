"""Identify supported handhelds using Linux DMI information."""
from __future__ import annotations

import re
from pathlib import Path
from typing import cast

from doomdeck.domain.device import DeviceMode, DeviceProfile


_DMI_DIR = Path("/sys/class/dmi/id")


def detect_device(requested: str = "auto") -> DeviceProfile:
    """Detect a device conservatively, or use an explicit user selection."""
    if requested in ("deck", "handheld", "desktop"):
        return DeviceProfile(cast(DeviceMode, requested), f"Explicit device selection: {requested}")
    if requested != "auto":
        raise ValueError(f"Unknown device selection: {requested}")

    try:
        vendor = (_DMI_DIR / "sys_vendor").read_text(encoding="utf-8").strip()
        product = (_DMI_DIR / "product_name").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return DeviceProfile("unknown", "DMI vendor or product information unavailable")

    normalized_vendor = vendor.casefold()
    normalized_product = product.casefold()
    evidence = f"DMI sys_vendor={vendor!r}, product_name={product!r}"
    if normalized_vendor == "valve" and normalized_product in ("jupiter", "galileo", "steam deck"):
        return DeviceProfile("deck", evidence)
    if normalized_vendor == "asustek computer inc." and re.fullmatch(
        r"(?:rog ally(?: x)?(?: (?:rc71l|rc72la))?|rc71l|rc72la)", normalized_product
    ):
        return DeviceProfile("handheld", evidence)
    if normalized_vendor == "lenovo" and (
        re.fullmatch(r"legion go(?: s)?(?: (?:8apu1|8arp1))?", normalized_product)
        or normalized_product in ("83e1", "83n6")
    ):
        return DeviceProfile("handheld", evidence)
    return DeviceProfile("unknown", evidence)
