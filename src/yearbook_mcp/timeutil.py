"""Timestamp parsing and timezone handling.

Every export writes times its own way. These helpers parse them without depending on the
Python version (``datetime.fromisoformat`` only accepts ``Z`` and odd fraction lengths from 3.11).
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .errors import InputError

_ISO = re.compile(
    r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})[T ](\d{1,2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?"
    r"\s*(Z|UTC|GMT|[+-]\d{2}:?\d{2})?\s*$",
    re.IGNORECASE,
)


def _offset(token: Optional[str]) -> timezone:
    if not token or token.upper() in ("Z", "UTC", "GMT"):
        return timezone.utc
    sign = -1 if token[0] == "-" else 1
    digits = token[1:].replace(":", "")
    return timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:4])))


def parse_timestamp(text: str) -> datetime:
    """Parse ``2024-03-01T12:00:00.123Z``, ``2024-03-01 12:00``, ``2024-03-01 08:00:00 -0500``.

    A timestamp without an offset is read as UTC, which is what Spotify and Netflix document
    for theirs. The result is always timezone-aware and in UTC.
    """
    m = _ISO.match(text)
    if not m:
        raise ValueError(f"not a timestamp: {text!r}")
    y, mo, d, h, mi, s, frac, off = m.groups()
    micro = int((frac or "0")[:6].ljust(6, "0"))
    dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0), micro, tzinfo=_offset(off))
    return dt.astimezone(timezone.utc)


def local_system_timezone() -> tuple[tzinfo, str, Optional[str]]:
    """Best guess at the computer's IANA timezone, without extra dependencies."""
    name = os.environ.get("TZ", "").lstrip(":")
    candidates = [name] if name else []
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            candidates.append(target.split("zoneinfo/", 1)[1])
    except OSError:
        pass
    try:
        tz_file = Path("/etc/timezone")
        if tz_file.is_file():
            candidates.append(tz_file.read_text(encoding="utf-8").strip())
    except OSError:
        pass
    for cand in candidates:
        try:
            return ZoneInfo(cand), cand, None
        except (ZoneInfoNotFoundError, ValueError):
            continue
    fixed = datetime.now().astimezone().tzinfo or timezone.utc
    offset = datetime.now(fixed).utcoffset() or timedelta(0)
    label = _format_offset(offset)
    return (
        timezone(offset),
        label,
        f"Could not find this computer's timezone name, so a fixed offset ({label}) is used "
        "and daylight saving time is ignored. Pass a timezone such as 'America/New_York' "
        "for exact hours.",
    )


def _format_offset(offset: timedelta) -> str:
    minutes = int(offset.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    minutes = abs(minutes)
    return f"UTC{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def resolve_timezone(name: Optional[str]) -> tuple[tzinfo, str, Optional[str]]:
    """Return (tzinfo, label, warning or None)."""
    if name is None or not str(name).strip():
        return local_system_timezone()
    name = str(name).strip()
    if name.upper() in ("UTC", "GMT", "Z"):
        return timezone.utc, "UTC", None
    m = re.fullmatch(r"(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?", name, re.IGNORECASE)
    if m:
        sign = -1 if m.group(1) == "-" else 1
        off = timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)) * sign
        if abs(off) > timedelta(hours=14):
            raise InputError(f"Timezone offset out of range: {name!r}.")
        return timezone(off), _format_offset(off), None
    try:
        return ZoneInfo(name), name, None
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise InputError(
            f"Unknown timezone {name!r}. Use an IANA name such as 'Asia/Shanghai' or "
            "'America/New_York', or an offset such as '+08:00'."
        ) from e


def to_local(dt: datetime, tz: tzinfo) -> datetime:
    """Convert to the user's wall clock. Naive datetimes are already wall-clock times."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def to_utc(dt: datetime, tz: tzinfo) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz).astimezone(timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_date_arg(value: Optional[str], what: str) -> Optional[date]:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as e:
        raise InputError(f"{what} must be a date like 2026-03-01, got {value!r}.") from e
