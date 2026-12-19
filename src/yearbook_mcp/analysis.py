"""Turn parsed events into a year in review: totals, rankings, rhythms and cross-platform moments.

Definitions (also in the README):

* A Spotify **play** is a stream of at least 30 seconds, the line Spotify itself uses for
  counting a stream. Shorter streams still add their minutes.
* A Netflix **view** is a row of at least one minute in the full history (or any row in the
  simple history, which has no lengths). Minutes come from the full history only.
* **Steps** per day: Apple Health records the same steps on an iPhone and a Watch. Adding
  them double counts, so a day's total is the larger of the per-device totals. This can be a
  little lower than the Health app's own merged figure on days you switched devices.
* All days and hours are on the user's wall clock in the chosen timezone.
"""

from __future__ import annotations

import bisect
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Iterable, Optional

from .errors import InputError
from .model import PLATFORM_NAMES, PLATFORMS, Dataset, Event
from .timeutil import to_local, to_utc

PLAY_MIN_SECONDS = 30
NETFLIX_MIN_SECONDS = 60
NIGHT_HOURS = range(0, 5)
NEW_ARTIST_HISTORY_DAYS = 180  # "new to you" needs about half a year of earlier history


@dataclass(slots=True)
class Item:
    event: Event
    local: Optional[datetime]  # None when only the date is known
    day: date


@dataclass
class View:
    """The events of one year (or date range), already on the user's clock."""

    ds: Dataset
    tz: tzinfo
    tz_label: str
    start: date
    end: date  # inclusive
    label: str
    items: list[Item] = field(default_factory=list)
    steps: dict[date, float] = field(default_factory=dict)  # deduplicated daily totals
    steps_by_source: dict[date, dict[str, float]] = field(default_factory=dict)
    netflix_profile: Optional[str] = None
    warnings: list[str] = field(default_factory=list)

    def of(self, platform: str, kind: Optional[str] = None) -> list[Item]:
        return [i for i in self.items if i.event.platform == platform and (kind is None or i.event.kind == kind)]


# --------------------------------------------------------------------------------- building views


def item_for(e: Event, tz: tzinfo) -> Item:
    if e.local_date is not None:
        return Item(e, None, e.local_date)
    local = to_local(e.start, tz)
    return Item(e, local, local.date())


def daily_steps(ds: Dataset, tz: tzinfo) -> dict[date, dict[str, float]]:
    per: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for (src, slot), value in ds.steps.items():
        d = datetime.fromtimestamp(slot, timezone.utc).astimezone(tz).date()
        per[d][src] += value
    return {d: dict(v) for d, v in per.items()}


def years_available(ds: Dataset, tz: tzinfo) -> dict[int, dict[str, int]]:
    out: dict[int, Counter] = defaultdict(Counter)
    for e in ds.events:
        out[item_for(e, tz).day.year][e.platform] += 1
    for d in daily_steps(ds, tz):
        out[d.year]["apple_health"] += 0  # mark presence
    return {y: dict(c) for y, c in sorted(out.items())}


def make_view(ds: Dataset, tz: tzinfo, tz_label: str, year: Optional[int] = None,
              start: Optional[date] = None, end: Optional[date] = None,
              netflix_profile: Optional[str] = None) -> View:
    if start or end:
        if not (start and end):
            raise InputError("Give both start_date and end_date, or neither.")
        if end < start:
            raise InputError("end_date is before start_date.")
        label = f"{start.isoformat()} – {end.isoformat()}"
    else:
        years = years_available(ds, tz)
        if year is None:
            if not years:
                raise InputError("The exports contain no dated activity.")
            year = max(years)
        elif year not in years:
            have = ", ".join(str(y) for y in years) or "none"
            raise InputError(f"No activity in {year}. Years with data: {have}.")
        start, end = date(year, 1, 1), date(year, 12, 31)
        label = str(year)
    profiles = {e.profile for e in ds.events if e.platform == "netflix" and e.profile}
    if netflix_profile is not None:
        match = [p for p in profiles if p.casefold() == netflix_profile.strip().casefold()]
        if not match:
            raise InputError(
                f"No Netflix profile named {netflix_profile!r}. Profiles: {', '.join(sorted(profiles)) or 'none'}."
            )
        netflix_profile = match[0]
    view = View(ds, tz, tz_label, start, end, label, netflix_profile=netflix_profile)
    for e in ds.events:
        if netflix_profile and e.platform == "netflix" and e.profile and e.profile != netflix_profile:
            continue
        it = item_for(e, tz)
        if start <= it.day <= end:
            view.items.append(it)
    for d, by_src in daily_steps(ds, tz).items():
        if start <= d <= end:
            view.steps_by_source[d] = by_src
            view.steps[d] = max(by_src.values())
    view.warnings = list(ds.warnings)
    if netflix_profile:
        view.warnings = [w for w in view.warnings if "Netflix history has several profiles" not in w]
    return view


# ------------------------------------------------------------------------------------- counting


def counts_as_activity(e: Event) -> bool:
    """Whether an event is one 'thing done' for rhythms, streaks and the busiest day."""
    if e.platform == "spotify":
        return (e.seconds or 0) >= PLAY_MIN_SECONDS
    if e.platform == "netflix":
        return e.seconds is None or e.seconds >= NETFLIX_MIN_SECONDS
    if e.platform == "youtube":
        return e.kind == "video"
    return True


def volume(e: Event) -> float:
    """The amount shown in the year strip: minutes where known, otherwise one per item."""
    if e.platform == "spotify":
        return (e.seconds or 0) / 60
    if e.platform == "netflix" and e.seconds is not None:
        return e.seconds / 60
    if e.platform == "apple_health":
        return (e.seconds or 0) / 60
    return 1.0


def _rank(counter: dict[Any, float], limit: int) -> list[tuple[Any, float]]:
    return sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))[:limit]


def _r(x: float, nd: int = 1) -> float:
    return round(x + 0.0, nd)


# ------------------------------------------------------------------------------ platform blocks


def spotify_block(view: View, top_n: int) -> Optional[dict]:
    items = view.of("spotify")
    if not items:
        return None
    tracks = [i for i in items if i.event.kind == "track"]
    pods = [i for i in items if i.event.kind == "podcast"]
    books = [i for i in items if i.event.kind == "audiobook"]
    artist_min: Counter = Counter()
    artist_plays: Counter = Counter()
    track_plays: Counter = Counter()
    track_min: Counter = Counter()
    album_min: Counter = Counter()
    skips = 0
    for i in tracks:
        e = i.event
        mins = (e.seconds or 0) / 60
        key = (e.title, e.creator)
        if e.creator:
            artist_min[e.creator] += mins
        track_min[key] += mins
        if e.group and e.creator:
            album_min[(e.group, e.creator)] += mins
        if (e.seconds or 0) >= PLAY_MIN_SECONDS:
            track_plays[key] += 1
            if e.creator:
                artist_plays[e.creator] += 1
        if e.skipped:
            skips += 1
    show_min: Counter = Counter()
    for i in pods:
        if i.event.creator:
            show_min[i.event.creator] += (i.event.seconds or 0) / 60
    music_minutes = sum((i.event.seconds or 0) for i in tracks) / 60
    block = {
        "music_minutes": round(music_minutes),
        "podcast_minutes": round(sum((i.event.seconds or 0) for i in pods) / 60),
        "audiobook_minutes": round(sum((i.event.seconds or 0) for i in books) / 60),
        "plays": sum(track_plays.values()),
        "distinct_tracks": len(track_plays),
        "distinct_artists": len(artist_plays),
        "skip_rate": _r(skips / len(tracks), 3) if tracks else None,
        "top_artists": [{"name": a, "minutes": round(m), "plays": artist_plays[a]} for a, m in _rank(artist_min, top_n)],
        "top_tracks": [
            {"title": t, "artist": a, "plays": n, "minutes": round(track_min[(t, a)])}
            for (t, a), n in sorted(track_plays.items(), key=lambda kv: (-kv[1], -track_min[kv[0]], str(kv[0])))[:top_n]
        ],
        "top_albums": [{"title": t, "artist": a, "minutes": round(m)} for (t, a), m in _rank(album_min, top_n)],
        "top_podcasts": [{"name": s, "minutes": round(m)} for s, m in _rank(show_min, top_n)],
    }
    # New artists: only meaningful when the history reaches well back before this period.
    earlier = [e for e in view.ds.events if e.platform == "spotify" and e.kind == "track"
               and item_for(e, view.tz).day < view.start]
    if earlier and min(item_for(e, view.tz).day for e in earlier) <= view.start - timedelta(days=NEW_ARTIST_HISTORY_DAYS):
        known = {e.creator for e in earlier if e.creator and (e.seconds or 0) >= PLAY_MIN_SECONDS}
        new = {a: m for a, m in artist_min.items() if a not in known and artist_plays[a] > 0}
        block["new_artists"] = len(new)
        block["top_new_artists"] = [{"name": a, "minutes": round(m)} for a, m in _rank(new, top_n)]
    return block


def youtube_block(view: View, top_n: int) -> Optional[dict]:
    items = view.of("youtube")
    if not items:
        return None
    videos = [i for i in items if i.event.kind == "video"]
    searches = [i for i in items if i.event.kind == "search"]
    channels = Counter(i.event.creator for i in videos if i.event.creator)
    titled = Counter((i.event.title, i.event.creator) for i in videos if i.event.title)
    return {
        "videos": len(videos),
        "removed_or_private": sum(1 for i in videos if not i.event.title),
        "distinct_channels": len(channels),
        "searches": len(searches),
        "top_channels": [{"name": c, "videos": n} for c, n in _rank(channels, top_n)],
        "most_rewatched": [
            {"title": t, "channel": c, "views": n} for (t, c), n in _rank(titled, top_n) if n > 1
        ],
    }


def youtube_music_block(view: View, top_n: int) -> Optional[dict]:
    items = view.of("youtube_music")
    if not items:
        return None
    artists = Counter(i.event.creator for i in items if i.event.creator)
    songs = Counter((i.event.title, i.event.creator) for i in items if i.event.title)
    return {
        "songs_played": len(items),
        "distinct_artists": len(artists),
        "top_artists": [{"name": a, "plays": n} for a, n in _rank(artists, top_n)],
        "top_songs": [{"title": t, "artist": a, "plays": n} for (t, a), n in _rank(songs, top_n)],
    }


def netflix_block(view: View, top_n: int) -> Optional[dict]:
    items = [i for i in view.of("netflix") if counts_as_activity(i.event)]
    if not items:
        return None
    timed = any(i.event.seconds is not None for i in items)
    show_min: Counter = Counter()
    show_views: Counter = Counter()
    show_eps: dict[str, set] = defaultdict(set)
    for i in items:
        e = i.event
        show = e.creator or e.title or "?"
        show_views[show] += 1
        if e.seconds:
            show_min[show] += e.seconds / 60
        if e.group:  # a series
            show_eps[show].add((e.group, e.title))
    ranked = _rank(show_min, top_n) if timed else _rank(show_views, top_n)
    top = []
    for show, _ in ranked:
        row: dict[str, Any] = {"show": show, "views": show_views[show]}
        if timed:
            row["minutes"] = round(show_min[show])
        if show_eps.get(show):
            row["episodes"] = len(show_eps[show])
        top.append(row)
    # Biggest binge: most distinct episodes of one series on one day.
    day_eps: dict[tuple[date, str], set] = defaultdict(set)
    for i in items:
        if i.event.group:
            day_eps[(i.day, i.event.creator or "?")].add((i.event.group, i.event.title))
    binge = None
    if day_eps:
        (d, show), eps = max(day_eps.items(), key=lambda kv: (len(kv[1]), kv[0][0]))
        if len(eps) >= 2:
            binge = {"date": d.isoformat(), "show": show, "episodes": len(eps)}
    block: dict[str, Any] = {
        "views": len(items),
        "distinct_titles": len(show_views),
        "series_episodes": sum(len(v) for v in show_eps.values()),
        "top_shows": top,
        "biggest_binge": binge,
    }
    if timed:
        block["minutes"] = round(sum(i.event.seconds or 0 for i in items) / 60)
    profiles = sorted({i.event.profile for i in items if i.event.profile})
    if profiles:
        block["profiles"] = profiles
    return block


def search_block(view: View, top_n: int, include_terms: bool) -> Optional[dict]:
    items = view.of("google_search")
    if not items:
        return None
    block: dict[str, Any] = {"searches": len(items), "distinct_queries": len({(i.event.title or "").casefold() for i in items})}
    if include_terms:
        terms = Counter((i.event.title or "").strip().casefold() for i in items if i.event.title)
        block["top_searches"] = [{"query": q, "count": n} for q, n in _rank(terms, top_n)]
    return block


def health_block(view: View, top_n: int) -> Optional[dict]:
    workouts = view.of("apple_health", "workout")
    if not workouts and not view.steps:
        return None
    block: dict[str, Any] = {}
    if view.steps:
        total = sum(view.steps.values())
        best_day, best = max(view.steps.items(), key=lambda kv: (kv[1], kv[0]))
        block.update({
            "steps": round(total),
            "days_with_steps": len(view.steps),
            "average_steps_per_day": round(total / len(view.steps)),
            "best_step_day": {"date": best_day.isoformat(), "steps": round(best)},
            "days_over_10000": sum(1 for v in view.steps.values() if v >= 10000),
            "step_sources": sorted({s for v in view.steps_by_source.values() for s in v}),
        })
    if workouts:
        by_type: dict[str, dict[str, float]] = defaultdict(lambda: {"count": 0, "minutes": 0.0, "km": 0.0})
        for i in workouts:
            row = by_type[i.event.title or "Workout"]
            row["count"] += 1
            row["minutes"] += (i.event.seconds or 0) / 60
            row["km"] += i.event.distance_km or 0
        ranked = sorted(by_type.items(), key=lambda kv: (-kv[1]["count"], -kv[1]["minutes"], kv[0]))[:top_n]
        block.update({
            "workouts": len(workouts),
            "workout_minutes": round(sum((i.event.seconds or 0) for i in workouts) / 60),
            "workout_km": _r(sum(i.event.distance_km or 0 for i in workouts)),
            "workout_kcal": round(sum(i.event.energy_kcal or 0 for i in workouts)),
            "workouts_by_type": [
                {"type": t, "count": int(v["count"]), "minutes": round(v["minutes"]), "km": _r(v["km"])}
                for t, v in ranked
            ],
        })
    return block


# ------------------------------------------------------------------------------ cross-platform


def activity_by_day(view: View) -> dict[date, Counter]:
    days: dict[date, Counter] = defaultdict(Counter)
    for i in view.items:
        if counts_as_activity(i.event) and i.event.platform != "apple_health":
            days[i.day][i.event.platform] += 1
    return days


def hours(view: View) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for p in PLATFORMS:
        counts = [0] * 24
        for i in view.items:
            if i.event.platform == p and i.local is not None and counts_as_activity(i.event):
                counts[i.local.hour] += 1
        if any(counts):
            out[p] = counts
    return out


def weekdays(view: View) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for p in PLATFORMS:
        counts = [0] * 7
        for i in view.items:
            if i.event.platform == p and counts_as_activity(i.event):
                counts[i.day.weekday()] += 1
        if any(counts):
            out[p] = counts
    return out


def longest_streak(days: Iterable[date]) -> Optional[dict]:
    ds = sorted(set(days))
    if not ds:
        return None
    best = (1, ds[0], ds[0])
    run_start = ds[0]
    for prev, cur in zip(ds, ds[1:]):
        if cur - prev != timedelta(days=1):
            run_start = cur
        length = (cur - run_start).days + 1
        if length > best[0]:
            best = (length, run_start, cur)
    return {"days": best[0], "from": best[1].isoformat(), "to": best[2].isoformat()}


def workout_soundtrack(view: View, top_n: int) -> Optional[dict]:
    """Spotify music played during Apple Health workouts.

    A stream counts when at least half of its played time falls inside a workout.
    """
    workouts = view.of("apple_health", "workout")
    tracks = [i for i in view.ds.events if i.platform == "spotify" and i.kind == "track" and (i.seconds or 0) > 0]
    if not workouts or not tracks:
        return None
    spans = []
    for t in tracks:
        s = to_utc(t.start, view.tz)
        spans.append((s, s + timedelta(seconds=t.seconds or 0), t))
    spans.sort(key=lambda x: x[0])
    starts = [s for s, _, _ in spans]
    longest = max((t.seconds or 0) for t in tracks)
    artist_sec: Counter = Counter()
    track_sec: Counter = Counter()
    with_music = 0
    music_sec = 0.0
    for w in workouts:
        ws = to_utc(w.event.start, view.tz)
        we = ws + timedelta(seconds=w.event.seconds or 0)
        lo = bisect.bisect_left(starts, ws - timedelta(seconds=longest))
        hi = bisect.bisect_right(starts, we)
        found = False
        for s, e, t in spans[lo:hi]:
            overlap = (min(e, we) - max(s, ws)).total_seconds()
            if overlap > 0 and overlap >= 0.5 * (e - s).total_seconds():
                found = True
                music_sec += overlap
                if t.creator:
                    artist_sec[t.creator] += overlap
                track_sec[(t.title, t.creator)] += overlap
        with_music += found
    if not with_music:
        return {"workouts_with_music": 0, "workouts": len(workouts)}
    return {
        "workouts": len(workouts),
        "workouts_with_music": with_music,
        "minutes": round(music_sec / 60),
        "top_artists": [{"name": a, "minutes": round(s / 60)} for a, s in _rank(artist_sec, top_n)],
        "top_tracks": [{"title": t, "artist": a, "minutes": round(s / 60)} for (t, a), s in _rank(track_sec, top_n)],
    }


def months(view: View) -> list[dict]:
    rows: dict[str, dict[str, Any]] = {}
    bucket: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for i in view.items:
        m = f"{i.day.year:04d}-{i.day.month:02d}"
        e = i.event
        row = rows.setdefault(m, {"month": m})
        if e.platform == "spotify" and e.kind == "track":
            row["spotify_minutes"] = row.get("spotify_minutes", 0) + (e.seconds or 0) / 60
            if e.creator:
                bucket[m]["artist"][e.creator] += (e.seconds or 0) / 60
            if (e.seconds or 0) >= PLAY_MIN_SECONDS and e.title:
                bucket[m]["track"][(e.title, e.creator)] += 1
        elif e.platform == "spotify" and e.kind == "podcast":
            row["podcast_minutes"] = row.get("podcast_minutes", 0) + (e.seconds or 0) / 60
        elif e.platform == "youtube" and e.kind == "video":
            row["youtube_videos"] = row.get("youtube_videos", 0) + 1
            if e.creator:
                bucket[m]["channel"][e.creator] += 1
        elif e.platform == "youtube_music":
            row["youtube_music_songs"] = row.get("youtube_music_songs", 0) + 1
            if e.creator:
                bucket[m]["ytm_artist"][e.creator] += 1
        elif e.platform == "netflix" and counts_as_activity(e):
            row["netflix_views"] = row.get("netflix_views", 0) + 1
            if e.seconds:
                row["netflix_minutes"] = row.get("netflix_minutes", 0) + e.seconds / 60
            bucket[m]["show"][e.creator or e.title or "?"] += (e.seconds / 60) if e.seconds else 1
        elif e.platform == "google_search":
            row["searches"] = row.get("searches", 0) + 1
        elif e.platform == "apple_health" and e.kind == "workout":
            row["workouts"] = row.get("workouts", 0) + 1
    step_m: dict[str, list[float]] = defaultdict(list)
    for d, v in view.steps.items():
        step_m[f"{d.year:04d}-{d.month:02d}"].append(v)
    for m, vals in step_m.items():
        rows.setdefault(m, {"month": m})["average_steps"] = round(sum(vals) / len(vals))
    for m, row in rows.items():
        b = bucket.get(m, {})
        for key, field_name in (("artist", "top_artist"), ("channel", "top_channel"),
                                ("ytm_artist", "top_music_artist"), ("show", "top_show")):
            if b.get(key):
                row[field_name] = _rank(b[key], 1)[0][0]
        if b.get("track"):
            (t, a), _ = _rank(b["track"], 1)[0]
            row["top_track"] = {"title": t, "artist": a}
        for k in ("spotify_minutes", "podcast_minutes", "netflix_minutes"):
            if k in row:
                row[k] = round(row[k])
    order = ["month", "spotify_minutes", "top_artist", "top_track", "podcast_minutes", "youtube_videos",
             "top_channel", "youtube_music_songs", "top_music_artist", "netflix_views", "netflix_minutes",
             "top_show", "searches", "average_steps", "workouts"]
    return [{k: rows[m][k] for k in order if k in rows[m]} for m in sorted(rows)]


def coverage(view: View) -> dict[str, dict]:
    out: dict[str, dict] = {}
    today = date.today()
    per: dict[str, list[date]] = defaultdict(list)
    for i in view.items:
        per[i.event.platform].append(i.day)
    if view.steps:
        per["apple_health"].extend(view.steps)
    for p in PLATFORMS:
        if p not in per:
            continue
        first, last = min(per[p]), max(per[p])
        gap_start = (first - view.start).days
        end_ref = min(view.end, today)
        gap_end = (end_ref - last).days
        info: dict[str, Any] = {"first": first.isoformat(), "last": last.isoformat(), "active_days": len(set(per[p]))}
        if gap_start > 20 or gap_end > 20:
            info["partial"] = True
        out[p] = info
    return out


METRIC_PLATFORM = {
    "spotify_music_minutes": "spotify", "youtube_videos": "youtube", "youtube_music_songs": "youtube_music",
    "netflix_minutes": "netflix", "netflix_views": "netflix", "google_searches": "google_search",
    "steps": "apple_health", "workouts": "apple_health",
}


def _same_day(d: date, year: int) -> date:
    try:
        return d.replace(year=year)
    except ValueError:  # 29 February
        return date(year, 2, 28)


def compare(view: View) -> Optional[dict]:
    """Headline numbers against the same dates of the previous year.

    Only apps whose history covers those dates in both years are compared, so a history that
    starts in July is never compared with a full year.
    """
    if not view.label.isdigit():
        return None
    prev_year = int(view.label) - 1
    if prev_year not in years_available(view.ds, view.tz):
        return None
    cov_now = coverage(view)
    if not cov_now:
        return None
    through = min(max(date.fromisoformat(c["last"]) for c in cov_now.values()), view.end)
    now = view if through == view.end else make_view(view.ds, view.tz, view.tz_label, start=view.start, end=through,
                                                      netflix_profile=view.netflix_profile)
    prev = make_view(view.ds, view.tz, view.tz_label, start=date(prev_year, 1, 1), end=_same_day(through, prev_year),
                     netflix_profile=view.netflix_profile)
    cov_now, cov_prev = coverage(now), coverage(prev)
    slack = timedelta(days=20)

    def complete(cov: dict, p: str, v: View) -> bool:
        c = cov.get(p)
        return bool(c) and date.fromisoformat(c["first"]) <= v.start + slack and date.fromisoformat(c["last"]) >= v.end - slack

    now_h, prev_h = headline_numbers(now), headline_numbers(prev)
    changes, skipped = {}, set()
    for key, value in now_h.items():
        p = METRIC_PLATFORM[key]
        if key not in prev_h or not prev_h[key]:
            continue
        if not (complete(cov_now, p, now) and complete(cov_prev, p, prev)):
            skipped.add(PLATFORM_NAMES[p])
            continue
        changes[key] = {"this_year": value, "last_year": prev_h[key],
                        "change_pct": _r((value - prev_h[key]) / prev_h[key] * 100)}
    if not changes:
        return None
    out: dict[str, Any] = {"year": prev_year, "from": view.start.isoformat()[5:], "through": through.isoformat()[5:],
                           "changes": changes}
    if skipped:
        out["not_compared"] = sorted(skipped)
        out["not_compared_reason"] = "the history does not cover the same dates in both years"
    return out


def headline_numbers(view: View) -> dict[str, float]:
    h: dict[str, float] = {}
    sp = [i.event for i in view.of("spotify", "track")]
    if sp:
        h["spotify_music_minutes"] = round(sum(e.seconds or 0 for e in sp) / 60)
    yt = view.of("youtube", "video")
    if yt:
        h["youtube_videos"] = len(yt)
    ym = view.of("youtube_music")
    if ym:
        h["youtube_music_songs"] = len(ym)
    nf = [i.event for i in view.of("netflix") if counts_as_activity(i.event)]
    if nf:
        if any(e.seconds is not None for e in nf):
            h["netflix_minutes"] = round(sum(e.seconds or 0 for e in nf) / 60)
        else:
            h["netflix_views"] = len(nf)
    gs = view.of("google_search")
    if gs:
        h["google_searches"] = len(gs)
    if view.steps:
        h["steps"] = round(sum(view.steps.values()))
    wo = view.of("apple_health", "workout")
    if wo:
        h["workouts"] = len(wo)
    return h


def moments(view: View) -> dict[str, Any]:
    out: dict[str, Any] = {}
    days = activity_by_day(view)
    if days:
        d, c = max(days.items(), key=lambda kv: (sum(kv[1].values()), kv[0]))
        out["busiest_day"] = {"date": d.isoformat(), "total": sum(c.values()),
                              "by_platform": {p: c[p] for p in PLATFORMS if c[p]}}
        out["active_days"] = len(days)
        all_days = [day for day in days]
        if view.steps:
            all_days += list(view.steps)
        out["longest_streak_any"] = longest_streak(all_days)
    streaks = {}
    for p in PLATFORMS:
        pdays = [i.day for i in view.items if i.event.platform == p and counts_as_activity(i.event)]
        if p == "apple_health":
            pdays += [d for d, v in view.steps.items() if v > 0]
        s = longest_streak(pdays)
        if s:
            streaks[p] = s
    out["longest_streaks"] = streaks
    hrs = hours(view)
    peak = {p: max(range(24), key=lambda h: (c[h], -h)) for p, c in hrs.items()}
    out["peak_hours"] = peak
    night_total = sum(sum(c[h] for h in NIGHT_HOURS) for c in hrs.values())
    all_total = sum(sum(c) for c in hrs.values())
    if all_total:
        out["night_owl_share"] = _r(night_total / all_total, 3)
        out["night_owl_by_platform"] = {p: _r(sum(c[h] for h in NIGHT_HOURS) / sum(c), 3) for p, c in hrs.items() if sum(c)}
    weekend = weekday_total = 0
    for d, c in days.items():
        if d.weekday() >= 5:
            weekend += sum(c.values())
        else:
            weekday_total += sum(c.values())
    if weekend + weekday_total:
        out["weekend_share"] = _r(weekend / (weekend + weekday_total), 3)
    plays = [i for i in view.items if i.event.platform == "spotify" and i.event.kind == "track"
             and (i.event.seconds or 0) >= PLAY_MIN_SECONDS and i.local is not None]
    if plays:
        first, last = plays[0], plays[-1]
        out["first_song"] = {"title": first.event.title, "artist": first.event.creator, "at": first.local.isoformat(timespec="minutes")}
        out["last_song"] = {"title": last.event.title, "artist": last.event.creator, "at": last.local.isoformat(timespec="minutes")}
        per_day = Counter((i.day, i.event.title, i.event.creator) for i in plays)
        (d, t, a), n = max(per_day.items(), key=lambda kv: (kv[1], kv[0][0]))
        if n >= 3:
            out["on_repeat"] = {"date": d.isoformat(), "title": t, "artist": a, "plays": n}
    vids = [i for i in view.items if i.event.platform == "youtube" and i.event.kind == "video" and i.local is not None]
    if vids:
        out["first_video"] = {"title": vids[0].event.title, "channel": vids[0].event.creator,
                              "at": vids[0].local.isoformat(timespec="minutes")}
    sound = workout_soundtrack(view, 5)
    if sound:
        out["workout_soundtrack"] = sound
    return out


# -------------------------------------------------------------------------------------- public


def summarize(view: View, top_n: int = 5, include_search_terms: bool = False) -> dict[str, Any]:
    if not 1 <= top_n <= 50:
        raise InputError("top_n must be between 1 and 50.")
    blocks = {
        "spotify": spotify_block(view, top_n),
        "youtube": youtube_block(view, top_n),
        "youtube_music": youtube_music_block(view, top_n),
        "netflix": netflix_block(view, top_n),
        "google_search": search_block(view, top_n, include_search_terms),
        "apple_health": health_block(view, top_n),
    }
    platforms = [p for p in PLATFORMS if blocks[p]]
    if not platforms:
        raise InputError(f"No activity between {view.start} and {view.end}.")
    result: dict[str, Any] = {
        "period": view.label,
        "timezone": view.tz_label,
        "platforms": [PLATFORM_NAMES[p] for p in platforms],
        "coverage": coverage(view),
        **{p: blocks[p] for p in platforms},
        "months": months(view),
        "hours": hours(view),
        "weekdays_mon_to_sun": weekdays(view),
        "moments": moments(view),
    }
    if view.netflix_profile:
        result["netflix_profile"] = view.netflix_profile
    cmp = compare(view)
    if cmp:
        result["compared_with_previous_year"] = cmp
    warnings = list(view.warnings)
    for p, info in result["coverage"].items():
        if info.get("partial"):
            warnings.append(
                f"{PLATFORM_NAMES[p]} data only covers {info['first']} to {info['last']} in this period, "
                "so its totals are for part of the period."
            )
    if warnings:
        result["warnings"] = warnings
    return result


TOP_KINDS = {
    "artists": ("spotify", "track"), "tracks": ("spotify", "track"), "albums": ("spotify", "track"),
    "podcasts": ("spotify", "podcast"), "audiobooks": ("spotify", "audiobook"),
    "channels": ("youtube", "video"), "videos": ("youtube", "video"),
    "youtube_searches": ("youtube", "search"),
    "music_artists": ("youtube_music", "song"), "music_songs": ("youtube_music", "song"),
    "shows": ("netflix", "view"), "titles": ("netflix", "view"),
    "searches": ("google_search", "search"),
    "workouts": ("apple_health", "workout"),
}


def filter_items(view: View, platform: str, kind: Optional[str], month: Optional[int] = None,
                 hour_from: Optional[int] = None, hour_to: Optional[int] = None,
                 weekday: Optional[int] = None, contains: Optional[str] = None) -> list[Item]:
    items = view.of(platform, kind)
    if month is not None:
        if not 1 <= month <= 12:
            raise InputError("month must be 1 to 12.")
        items = [i for i in items if i.day.month == month]
    if hour_from is not None or hour_to is not None:
        lo = 0 if hour_from is None else hour_from
        hi = 23 if hour_to is None else hour_to
        if not (0 <= lo <= 23 and 0 <= hi <= 23):
            raise InputError("hour_from and hour_to must be 0 to 23.")
        def in_hours(h: int) -> bool:
            return lo <= h <= hi if lo <= hi else (h >= lo or h <= hi)  # 22..3 wraps past midnight
        items = [i for i in items if i.local is not None and in_hours(i.local.hour)]
    if weekday is not None:
        if not 0 <= weekday <= 6:
            raise InputError("weekday must be 0 (Monday) to 6 (Sunday).")
        items = [i for i in items if i.day.weekday() == weekday]
    if contains:
        needle = contains.casefold()
        items = [i for i in items if any(needle in (x or "").casefold() for x in (i.event.title, i.event.creator, i.event.group))]
    return items


def top_items(view: View, what: str, limit: int = 10, **filters: Any) -> dict[str, Any]:
    if what not in TOP_KINDS:
        raise InputError(f"Unknown list {what!r}. Choose one of: {', '.join(TOP_KINDS)}.")
    if not 1 <= limit <= 200:
        raise InputError("limit must be between 1 and 200.")
    platform, kind = TOP_KINDS[what]
    items = filter_items(view, platform, kind, **filters)
    rows: list[dict[str, Any]] = []
    if platform == "spotify":
        mins: Counter = Counter()
        plays: Counter = Counter()
        for i in items:
            e = i.event
            key = {"artists": e.creator, "tracks": (e.title, e.creator), "albums": (e.group, e.creator),
                   "podcasts": e.creator, "audiobooks": e.creator}[what]
            if key is None or (isinstance(key, tuple) and key[0] is None):
                continue
            mins[key] += (e.seconds or 0) / 60
            if (e.seconds or 0) >= PLAY_MIN_SECONDS:
                plays[key] += 1
        order = sorted(mins, key=lambda k: (-plays[k], -mins[k], str(k))) if what == "tracks" else \
            sorted(mins, key=lambda k: (-mins[k], -plays[k], str(k)))
        for k in order[:limit]:
            if what in ("tracks", "albums"):
                rows.append({"title": k[0], "artist": k[1], "plays": plays[k], "minutes": _r(mins[k])})
            else:
                rows.append({"name": k, "plays": plays[k], "minutes": _r(mins[k])})
        metric = "plays" if what == "tracks" else "minutes"
    elif platform == "netflix":
        counted = [i for i in items if counts_as_activity(i.event)]
        timed = any(i.event.seconds is not None for i in counted)
        mins = Counter()
        views: Counter = Counter()
        for i in counted:
            e = i.event
            key = (e.creator or e.title) if what == "shows" else (e.creator, e.group, e.title)
            views[key] += 1
            mins[key] += (e.seconds or 0) / 60
        order = sorted(views, key=lambda k: (-(mins[k] if timed else views[k]), -views[k], str(k)))
        for k in order[:limit]:
            row: dict[str, Any] = {"show": k, "views": views[k]} if what == "shows" else \
                {"show": k[0], "season": k[1], "title": k[2], "views": views[k]}
            if timed:
                row["minutes"] = _r(mins[k])
            rows.append(row)
        metric = "minutes" if timed else "views"
    elif platform == "apple_health":
        agg: dict[str, dict[str, float]] = defaultdict(lambda: {"count": 0, "minutes": 0.0, "km": 0.0, "kcal": 0.0})
        for i in items:
            a = agg[i.event.title or "Workout"]
            a["count"] += 1
            a["minutes"] += (i.event.seconds or 0) / 60
            a["km"] += i.event.distance_km or 0
            a["kcal"] += i.event.energy_kcal or 0
        for t, a in sorted(agg.items(), key=lambda kv: (-kv[1]["count"], -kv[1]["minutes"], kv[0]))[:limit]:
            rows.append({"type": t, "count": int(a["count"]), "minutes": round(a["minutes"]),
                         "km": _r(a["km"]), "kcal": round(a["kcal"])})
        metric = "count"
    else:
        counter: Counter = Counter()
        for i in items:
            e = i.event
            if what in ("channels", "music_artists"):
                key = e.creator
            elif what in ("videos", "music_songs"):
                key = (e.title, e.creator) if e.title else None
            else:  # searches
                key = (e.title or "").strip().casefold() or None
            if key:
                counter[key] += 1
        for k, n in _rank(counter, limit):
            if what in ("videos", "music_songs"):
                rows.append({"title": k[0], ("channel" if what == "videos" else "artist"): k[1], "count": n})
            elif what in ("searches", "youtube_searches"):
                rows.append({"query": k, "count": n})
            else:
                rows.append({"name": k, "count": n})
        metric = "count"
    return {"list": what, "period": view.label, "timezone": view.tz_label, "ranked_by": metric,
            "matching_items": len(items), "rows": rows}


SERIES_BY = ("day", "week", "month", "weekday", "hour")


def series(view: View, platform: str, by: str = "month") -> dict[str, Any]:
    if platform not in PLATFORMS:
        raise InputError(f"Unknown platform {platform!r}. Choose one of: {', '.join(PLATFORMS)}.")
    if by not in SERIES_BY:
        raise InputError(f"by must be one of: {', '.join(SERIES_BY)}.")
    values: Counter = Counter()
    unit = {"spotify": "minutes", "youtube": "videos", "youtube_music": "songs", "netflix": "views",
            "google_search": "searches", "apple_health": "steps"}[platform]
    items = [i for i in view.of(platform) if counts_as_activity(i.event) or platform == "spotify"]
    if platform == "netflix" and any(i.event.seconds is not None for i in items):
        unit = "minutes"
    if platform == "youtube":
        items = [i for i in items if i.event.kind == "video"]

    def key_for(d: date, hour: Optional[int]) -> Any:
        if by == "day":
            return d.isoformat()
        if by == "week":
            y, w, _ = d.isocalendar()
            return f"{y}-W{w:02d}"
        if by == "month":
            return f"{d.year:04d}-{d.month:02d}"
        if by == "weekday":
            return ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][d.weekday()]
        return hour

    if platform == "apple_health":
        if by == "hour":
            raise InputError("Steps are counted per day; use by='day', 'week', 'month' or 'weekday'.")
        for d, v in view.steps.items():
            values[key_for(d, None)] += v
    else:
        for i in items:
            if by == "hour" and i.local is None:
                continue
            amount = (i.event.seconds or 0) / 60 if unit == "minutes" else 1
            values[key_for(i.day, i.local.hour if i.local else None)] += amount
    if by == "weekday":
        keys = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    elif by == "hour":
        keys = list(range(24))
    else:
        keys = sorted(values)
    return {"platform": PLATFORM_NAMES[platform], "by": by, "unit": unit, "period": view.label,
            "timezone": view.tz_label,
            "points": [{"key": k, "value": _r(values.get(k, 0))} for k in keys]}


def day_detail(ds: Dataset, tz: tzinfo, tz_label: str, day: date, limit: int = 300) -> dict[str, Any]:
    rows = []
    for e in ds.events:
        it = item_for(e, tz)
        if it.day != day:
            continue
        row: dict[str, Any] = {"platform": PLATFORM_NAMES[e.platform], "kind": e.kind}
        if it.local is not None:
            row["time"] = it.local.strftime("%H:%M")
        for k in ("title", "creator"):
            v = getattr(e, k)
            if v:
                row[k] = v
        if e.seconds is not None:
            row["minutes"] = _r(e.seconds / 60)
        if e.distance_km:
            row["km"] = _r(e.distance_km, 2)
        rows.append(row)
    rows.sort(key=lambda r: r.get("time", "99:99"))
    steps = daily_steps(ds, tz).get(day)
    out: dict[str, Any] = {"date": day.isoformat(), "weekday": day.strftime("%A"), "timezone": tz_label,
                           "items": len(rows), "events": rows[:limit]}
    if len(rows) > limit:
        out["truncated"] = True
    if steps:
        out["steps"] = round(max(steps.values()))
    return out
