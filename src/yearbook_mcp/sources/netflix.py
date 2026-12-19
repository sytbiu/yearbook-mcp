"""Netflix viewing history.

* Simple history from the "Viewing activity" page (``NetflixViewingHistory.csv``): columns
  ``Title,Date``. The date is a local calendar date written in the account's locale
  (``1/31/26``, ``31/01/2026``, ``2026/1/31`` …), newest first, and there is no time or length.
* Full data download (``CONTENT_INTERACTION/ViewingActivity.csv``): columns ``Profile Name``,
  ``Start Time`` (UTC, ``2026-01-31 21:03:29``), ``Duration`` (``00:42:10``), ``Attributes``,
  ``Title``, ``Supplemental Video Type`` (trailers and previews; left out), ``Device Type``,
  ``Bookmark``, ``Latest Bookmark``, ``Country``.

Titles look like ``Show: Season 1: Episode`` (or ``剧名：第 1 季：集名``); the show and season
are split off when the second part names a season, series, part, volume, chapter or book.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timezone
from typing import Optional

from ..model import Event
from ..timeutil import parse_timestamp

_SEASONISH = re.compile(
    r"^(?:(?:Season|Series|Part|Volume|Vol\.|Chapter|Book|Collection|Temporada|Staffel|Saison|Stagione|Seizoen|Sezon|Сезон)\s*\S+.*"
    r"|(?:Limited Series|Miniseries|Mini-Series|Season \d+)"
    r"|第\s*[\d一二三四五六七八九十百]+\s*[季部章卷篇]"
    r"|.*\b(?:Season|Series|Temporada|Staffel|Saison)\b.*)$",
    re.IGNORECASE,
)
_SEP = re.compile(r"\s*[:：]\s*")


def split_title(title: str) -> tuple[str, Optional[str], Optional[str]]:
    """Return (show or movie title, season, episode).

    ``Narcos: Mexico: Season 1: Episode`` gives ("Narcos: Mexico", "Season 1", "Episode").
    """
    title = title.strip()
    seps = list(_SEP.finditer(title))
    for i, sep in enumerate(seps):
        nxt = seps[i + 1] if i + 1 < len(seps) else None
        part = title[sep.end(): nxt.start() if nxt else len(title)]
        show_so_far = title[: sep.start()]
        numbered = bool(show_so_far) and re.fullmatch(re.escape(show_so_far) + r"\s*\d+", part.strip())
        if sep.start() > 0 and (numbered or _SEASONISH.match(part)):
            show = title[: sep.start()]
            episode = title[nxt.end():].strip() if nxt else None
            return show, part.strip(), episode or None
    return title, None, None


def _duration(text: str) -> Optional[float]:
    m = re.fullmatch(r"\s*(\d+):(\d{2}):(\d{2})\s*", text or "")
    if not m:
        return None
    h, mi, s = (int(x) for x in m.groups())
    return h * 3600 + mi * 60 + s


class Counters:
    def __init__(self) -> None:
        self.supplemental = 0
        self.bad = 0
        self.profiles: dict[str, float] = {}
        self.date_order: Optional[str] = None
        self.ambiguous_dates = False


def _rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def parse_full(text: str, source: str, counters: Counters) -> list[Event]:
    out: list[Event] = []
    for r in _rows(text):
        r = {(k or "").strip(): (v or "") for k, v in r.items()}
        if r.get("Supplemental Video Type", "").strip():
            counters.supplemental += 1
            continue
        try:
            start = parse_timestamp(r["Start Time"])
        except (KeyError, ValueError):
            counters.bad += 1
            continue
        secs = _duration(r.get("Duration", ""))
        title = r.get("Title", "").strip()
        if not title:
            counters.bad += 1
            continue
        show, season, episode = split_title(title)
        profile = r.get("Profile Name", "").strip() or None
        if profile:
            counters.profiles[profile] = counters.profiles.get(profile, 0) + (secs or 0)
        out.append(Event("netflix", "view", start, secs, episode or title, show, season,
                         profile=profile, source_file=source))
    return out


_DATE = re.compile(r"^\s*(\d{1,4})[/.\-](\d{1,2})[/.\-](\d{1,4})\s*$")


def _interpret(a: int, b: int, c: int, order: str) -> Optional[date]:
    if order == "ymd":
        y, m, d = a, b, c
    elif order == "mdy":
        m, d, y = a, b, c
    else:
        d, m, y = a, b, c
    if y < 100:
        y += 2000
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _disorder(dates: list[date]) -> int:
    """How many neighbours break the newest-first order Netflix writes."""
    return sum(1 for x, y in zip(dates, dates[1:]) if y > x)


def parse_simple(text: str, source: str, counters: Counters) -> list[Event]:
    rows = []
    for r in _rows(text):
        r = {(k or "").strip(): (v or "") for k, v in r.items()}
        title = r.get("Title", "").strip()
        m = _DATE.match(r.get("Date", ""))
        if not title or not m:
            counters.bad += 1
            continue
        rows.append((title, tuple(int(x) for x in m.groups()), len(m.group(1))))
    if not rows:
        return []
    candidates = ["ymd"] if all(width == 4 for _, _, width in rows) else ["mdy", "dmy"]
    best = None
    for order in candidates:
        dates = [_interpret(*parts, order) for _, parts, _ in rows]
        if any(d is None for d in dates):
            continue
        key = _disorder(dates)  # type: ignore[arg-type]
        if best is None or key < best[0]:
            best = (key, order, dates, False)
        elif key == best[0]:
            best = (best[0], best[1], best[2], True)  # both readings fit equally well
    if best is None:
        counters.bad += len(rows)
        return []
    _, order, dates, ambiguous = best
    counters.date_order = order
    counters.ambiguous_dates = ambiguous
    out: list[Event] = []
    for (title, _, _), d in zip(rows, dates):
        show, season, episode = split_title(title)
        # Noon is only a placeholder; local_date is what counts and precise is False.
        out.append(Event("netflix", "view", datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc),
                         None, episode or title, show, season, local_date=d, source_file=source))
    return out


def sniff(head: bytes) -> Optional[str]:
    first = head.decode("utf-8-sig", "ignore").splitlines()[0] if head else ""
    cols = [c.strip().strip('"') for c in first.split(",")]
    if "Profile Name" in cols and "Start Time" in cols and "Title" in cols:
        return "netflix-full"
    if cols[:2] == ["Title", "Date"]:
        return "netflix-simple"
    return None

