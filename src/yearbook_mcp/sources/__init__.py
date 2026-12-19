"""Recognise export files by their content and parse them into one Dataset."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone

from ..errors import InputError
from ..files import FileRef, iter_files
from ..model import Dataset, Event, FileResult
from . import apple_health, google, netflix, spotify

MAX_TEXT_BYTES = 1_500_000_000  # JSON / CSV / HTML files are read whole; refuse absurd sizes


def _decode(raw: bytes) -> str:
    return raw.decode("utf-8-sig", errors="replace")


def _sniff(ref: FileRef) -> str | None:
    head = ref.peek(65536)
    if head.startswith(b"\xef\xbb\xbf"):
        head = head[3:]
    if ref.suffix == ".json":
        kind = spotify.sniff(head)
        if kind:
            return kind
        if google.sniff_json(head):
            return "takeout-json"
        return None
    if ref.suffix == ".csv":
        return netflix.sniff(head)
    if ref.suffix in (".html", ".htm"):
        return "takeout-html" if google.sniff_html(head) else None
    if ref.suffix == ".xml":
        return "apple-health" if apple_health.sniff(head) else None
    return None


def _day(e: Event) -> str:
    return e.local_date.isoformat() if e.local_date else e.start.date().isoformat()


def _sort_key(e: Event) -> datetime:
    if e.start.tzinfo is None:
        return e.start
    return e.start.astimezone(timezone.utc).replace(tzinfo=None)


def load(paths: list[str]) -> Dataset:
    ds = Dataset()
    parsed: list[tuple[FileResult, list[Event]]] = []
    health_steps: dict[int, dict] = {}  # id(FileResult) -> that file's steps
    for ref in iter_files(paths):
        res = FileResult(ref.name)
        try:
            fmt = _sniff(ref)
        except Exception as e:  # unreadable member, permission error
            res.status, res.note = "error", f"could not read: {e}"
            ds.files.append(res)
            continue
        if fmt is None:
            res.status, res.note = "ignored", "not a supported activity file"
            ds.files.append(res)
            continue
        res.fmt = fmt
        try:
            steps: dict = {}
            events = _parse(ref, fmt, res, ds, steps)
            if steps:
                health_steps[id(res)] = steps
        except Exception as e:
            res.status, res.note = "error", f"could not parse ({type(e).__name__}: {e})"
            ds.files.append(res)
            continue
        res.events = len(events)
        if events:
            days = [_day(e) for e in events]
            res.first, res.last = min(days), max(days)
            res.platform = "+".join(sorted({e.platform for e in events}))
        elif fmt == "apple-health" and steps:
            res.platform = "apple_health"
        parsed.append((res, events))
        ds.files.append(res)
    _merge(parsed, ds, health_steps)
    if not ds.events and not ds.steps:
        found = ", ".join(f.name for f in ds.files[:5]) or "no files"
        raise InputError(
            "No supported activity data found (looked at: " + found + "). Supported: Spotify "
            "streaming history, Google Takeout YouTube / YouTube Music / Search history (JSON or "
            "HTML), Netflix viewing history CSV, Apple Health export.xml."
        )
    ds.events.sort(key=_sort_key)
    return ds


def _read_text(ref: FileRef) -> str:
    if ref.size > MAX_TEXT_BYTES:
        raise ValueError(f"file is larger than {MAX_TEXT_BYTES // 1_000_000} MB")
    with ref.open() as fh:
        return _decode(fh.read())


def _load_list(ref: FileRef) -> list:
    data = json.loads(_read_text(ref))
    if not isinstance(data, list):
        raise ValueError("expected a JSON list")
    return data


def _parse(ref: FileRef, fmt: str, res: FileResult, ds: Dataset, steps: dict) -> list[Event]:
    notes: list[str] = []
    if fmt in ("spotify-extended", "spotify-account"):
        c = spotify.Counters()
        parser = spotify.parse_extended if fmt == "spotify-extended" else spotify.parse_account
        events = parser(_load_list(ref), ref.name, c)
        if c.private:
            notes.append(f"{c.private} private-session streams left out")
        if c.unknown:
            notes.append(f"{c.unknown} streams without track or episode names")
        if c.bad:
            notes.append(f"{c.bad} unreadable entries")
    elif fmt == "takeout-json":
        c = google.Counters()
        events = google.parse_activity_json(_load_list(ref), ref.name, c)
        _google_notes(c, notes)
    elif fmt == "takeout-html":
        c = google.Counters()
        events = google.parse_activity_html(_read_text(ref), ref.name, c)
        _google_notes(c, notes)
    elif fmt in ("netflix-full", "netflix-simple"):
        c = netflix.Counters()
        text = _read_text(ref)
        if fmt == "netflix-full":
            events = netflix.parse_full(text, ref.name, c)
            if c.supplemental:
                notes.append(f"{c.supplemental} trailers and previews left out")
            if len(c.profiles) > 1:
                names = ", ".join(sorted(c.profiles))
                notes.append(f"profiles: {names}")
                ds.warnings.append(
                    f"The Netflix history has several profiles ({names}). All are counted unless "
                    "netflix_profile names one."
                )
        else:
            events = netflix.parse_simple(text, ref.name, c)
            if c.date_order:
                readable = {"mdy": "month/day/year", "dmy": "day/month/year", "ymd": "year/month/day"}[c.date_order]
                notes.append(f"dates read as {readable}")
                if c.ambiguous_dates:
                    ds.warnings.append(
                        f"{ref.name}: every date fits both month/day and day/month; read as "
                        f"{readable}. Check one date you remember if this looks wrong."
                    )
        if c.bad:
            notes.append(f"{c.bad} unreadable rows")
    elif fmt == "apple-health":
        c = apple_health.Counters()
        with ref.open() as fh:
            events = apple_health.parse(fh, ref.name, steps, c)
        if c.step_records:
            notes.append(f"{c.step_records} step records from {len(c.sources)} device(s)")
            if steps:
                slots = [s for (_, s) in steps]
                res.first = datetime.fromtimestamp(min(slots), timezone.utc).date().isoformat()
                res.last = datetime.fromtimestamp(max(slots), timezone.utc).date().isoformat()
        if c.bad:
            notes.append(f"{c.bad} unreadable entries")
    else:  # pragma: no cover
        raise ValueError(fmt)
    if not events and not steps:
        res.status = "skipped"
        notes.insert(0, "no activity entries in this file")
    res.note = "; ".join(notes) or None
    return events


def _google_notes(c: google.Counters, notes: list[str]) -> None:
    if c.ads:
        notes.append(f"{c.ads} ads left out")
    if c.unparsed_dates:
        notes.append(
            f"{c.unparsed_dates} entries with a date format this tool cannot read (export as JSON to fix)"
        )
    if c.bad:
        notes.append(f"{c.bad} unreadable entries")


def _merge(parsed: list[tuple[FileResult, list[Event]]], ds: Dataset, health_steps: dict[int, dict]) -> None:
    """Combine files, avoiding double counting when the same history comes twice."""
    by_fmt: dict[str, list[tuple[FileResult, list[Event]]]] = defaultdict(list)
    for res, events in parsed:
        if res.fmt:
            by_fmt[res.fmt].append((res, events))

    # Each Apple Health export is a full snapshot: use the newest one only.
    health = by_fmt.get("apple-health", [])
    if len(health) > 1:
        health.sort(key=lambda item: (item[0].last or "", item[0].events + len(health_steps.get(id(item[0]), {}))))
        for res, _ in health[:-1]:
            res.status = "skipped"
            res.note = "an older or smaller Apple Health export; the newest one is used"
        by_fmt["apple-health"] = health[-1:]
    for res, _ in by_fmt.get("apple-health", []):
        ds.steps.update(health_steps.get(id(res), {}))

    def drop(fmt: str, why: str) -> None:
        for res, _ in by_fmt.pop(fmt, []):
            res.status = "skipped"
            res.note = why + (f"; {res.note}" if res.note else "")

    # Prefer the richer copy of the same history.
    if "spotify-extended" in by_fmt and "spotify-account" in by_fmt:
        drop("spotify-account", "the extended streaming history is used instead")
    if "netflix-full" in by_fmt and "netflix-simple" in by_fmt:
        drop("netflix-simple", "the full Netflix data download is used instead")
    if "takeout-json" in by_fmt and "takeout-html" in by_fmt:
        json_kinds = {(e.platform, e.kind) for _, evs in by_fmt["takeout-json"] for e in evs}
        keep = []
        for res, evs in by_fmt["takeout-html"]:
            kinds = {(e.platform, e.kind) for e in evs}
            if kinds and kinds <= json_kinds:
                res.status = "skipped"
                res.note = "the JSON copy of this history is used instead"
            else:
                keep.append((res, evs))
        by_fmt["takeout-html"] = keep

    seen: set = set()
    for items in by_fmt.values():
        for res, events in items:
            dupes = 0
            for e in events:
                key = (e.platform, e.kind, e.start, e.title, e.creator, e.local_date, e.profile, e.seconds)
                if key in seen:
                    dupes += 1
                    continue
                seen.add(key)
                ds.events.append(e)
            if dupes:
                res.note = (res.note + "; " if res.note else "") + f"{dupes} duplicates of other files skipped"
                if dupes == len(events):
                    res.status = "skipped"
