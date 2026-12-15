"""Synapse directory timestamps and session datetime precision."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import PurePosixPath

DEFAULT_DATETIME_PRECISION = "minute"

DATETIME_PRECISIONS = {
    "second": "Seconds (full precision)",
    "minute": "Minutes",
    "hour": "Hours",
    "day": "Date only (day)",
    "month": "Month",
    "year": "Year",
}


def format_session_datetime(value: str, precision: str = "second") -> str:
    """Display a saved session using only the components its precision includes."""
    formats = {
        "second": "%Y-%m-%d %H:%M:%S",
        "minute": "%Y-%m-%d %H:%M",
        "hour": "%Y-%m-%d %H",
        "day": "%Y-%m-%d",
        "month": "%Y-%m",
        "year": "%Y",
    }
    if precision not in formats:
        raise ValueError("Choose a valid session datetime precision.")
    return datetime.fromisoformat(value).strftime(formats[precision])


def truncate_datetime(value: datetime, precision: str = "second") -> datetime:
    """Clear smaller units without rounding or changing the timezone.

    Day precision uses midnight; month and year precision also use the first
    day of the period. Full precision retains seconds, matching Synapse names.
    """
    if not isinstance(precision, str) or precision not in DATETIME_PRECISIONS:
        raise ValueError("Choose a valid session datetime precision.")
    units = tuple(DATETIME_PRECISIONS)
    replacements = {"microsecond": 0}
    for unit in units[: units.index(precision)]:
        replacements[unit] = 1 if unit in ("day", "month") else 0
    return value.replace(**replacements)


def parse_synapse_datetime(path: str, precision: str = "second") -> datetime | None:
    """Parse a terminal ``-yymmdd-hhmmss`` directory suffix in local time.

    Search the block name first, then its nearest parent directories. Years
    map to 2000–2099. Return None for an absent or invalid timestamp; an invalid
    suffix on the nearest matching directory does not fall back to a parent.
    """
    if not isinstance(precision, str) or precision not in DATETIME_PRECISIONS:
        raise ValueError("Choose a valid session datetime precision.")
    for name in reversed(PurePosixPath(path.replace("\\", "/")).parts):
        match = re.search(r"-([0-9]{6})-([0-9]{6})\Z", name)
        if match is None:
            continue
        day, clock = match.groups()
        try:
            value = datetime(
                2000 + int(day[:2]),
                int(day[2:4]),
                int(day[4:]),
                int(clock[:2]),
                int(clock[2:4]),
                int(clock[4:]),
            )
        except ValueError:
            return None
        return truncate_datetime(value, precision)
    return None
