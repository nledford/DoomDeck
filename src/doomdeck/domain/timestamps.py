"""Timestamp formats used in backup, log, and staging names."""
from __future__ import annotations

import datetime


def second_stamp(moment: datetime.datetime) -> str:
    return moment.strftime("%Y%m%d-%H%M%S")


def unique_stamp(moment: datetime.datetime) -> str:
    return moment.strftime("%Y%m%d-%H%M%S-%f")
