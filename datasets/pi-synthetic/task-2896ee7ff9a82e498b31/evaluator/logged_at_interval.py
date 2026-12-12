"""Interpret reported UTC time at its own precision, not the observer's precision."""

import datetime as dt
from decimal import Decimal
import re


def logged_at_interval(value: str) -> tuple[dt.datetime, dt.datetime]:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("logged_at must be an ISO-8601 UTC string ending in Z")
    instant = dt.datetime.fromisoformat(value[:-1] + "+00:00")
    clock = re.search(r"[Tt ](\d{2}(?::?\d{2}){0,2})(?:[.,](\d+))?Z$", value)
    if clock is None:
        raise ValueError("logged_at must contain an ISO-8601 time")
    unit = {2: 3600, 4: 60, 6: 1}[len(clock[1].replace(":", ""))]
    fraction = clock[2]
    if fraction:
        fractional_microseconds = int(Decimal("0." + fraction) * unit * 1_000_000)
        instant = instant.replace(microsecond=0) + dt.timedelta(microseconds=fractional_microseconds)
        quantum = dt.timedelta(seconds=float(Decimal(unit) * Decimal(10) ** -len(fraction)))
    else:
        quantum = dt.timedelta(seconds=unit)
    quantum = max(quantum, dt.datetime.resolution)
    return instant - quantum, instant + quantum
