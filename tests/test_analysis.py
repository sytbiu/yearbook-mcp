from datetime import date, datetime, timedelta, timezone

import pytest

from yearbook_mcp import analysis
from yearbook_mcp.errors import InputError
from yearbook_mcp.model import Dataset, Event
from yearbook_mcp.timeutil import resolve_timezone

UTC = timezone.utc
NY, NY_LABEL, _ = resolve_timezone("America/New_York")


def ev(platform, kind, start, seconds=None, title=None, creator=None, **kw):
    return Event(platform, kind, start, seconds, title, creator, **kw)


def at(y, m, d, h=12, mi=0):
    """A New York wall-clock time, as UTC."""
    return datetime(y, m, d, h, mi, tzinfo=NY).astimezone(UTC)


def view(ds, year=2026, **kw):
    return analysis.make_view(ds, NY, NY_LABEL, year, **kw)


def test_day_boundaries_follow_the_users_timezone():
    # 03:30 UTC on Jan 1 is still Dec 31 in New York.
    ds = Dataset(events=[ev("youtube", "video", datetime(2026, 1, 1, 3, 30, tzinfo=UTC), title="v", creator="c")])
    years = analysis.years_available(ds, NY)
    assert list(years) == [2025]
    utc_years = analysis.years_available(ds, UTC)
    assert list(utc_years) == [2026]


def test_spotify_counting_rules():
    ds = Dataset(events=[
        ev("spotify", "track", at(2026, 1, 5), 200, "Song A", "Artist 1", group="Album"),
        ev("spotify", "track", at(2026, 1, 5, 13), 29, "Song A", "Artist 1", skipped=True),  # under 30 s: no play
        ev("spotify", "track", at(2026, 1, 6), 30, "Song B", "Artist 2"),  # exactly 30 s: a play
        ev("spotify", "track", at(2026, 1, 7), 600, "Song C", "Artist 2"),
        ev("spotify", "podcast", at(2026, 1, 7, 8), 1800, "Ep", "Show"),
    ])
    s = analysis.summarize(view(ds))["spotify"]
    assert s["plays"] == 3 and s["distinct_tracks"] == 3 and s["distinct_artists"] == 2
    assert s["music_minutes"] == round((200 + 29 + 30 + 600) / 60)
    assert s["podcast_minutes"] == 30
    assert s["skip_rate"] == round(1 / 4, 3)
    assert [a["name"] for a in s["top_artists"]] == ["Artist 2", "Artist 1"]  # by minutes
    assert s["top_artists"][1] == {"name": "Artist 1", "minutes": round(229 / 60), "plays": 1}
    assert s["top_tracks"][0]["title"] in ("Song A", "Song B", "Song C")
    assert s["top_podcasts"] == [{"name": "Show", "minutes": 30}]
    assert "new_artists" not in s  # no history before 2026


def test_new_artists_need_earlier_history():
    ds = Dataset(events=[
        ev("spotify", "track", at(2025, 6, 1), 200, "Old", "Known"),
        ev("spotify", "track", at(2026, 2, 1), 200, "Old", "Known"),
        ev("spotify", "track", at(2026, 2, 1, 14), 400, "New", "Fresh"),
        ev("spotify", "track", at(2026, 2, 1, 15), 10, "Blip", "Skipped Quickly"),
    ])
    s = analysis.summarize(view(ds))["spotify"]
    assert s["new_artists"] == 1 and s["top_new_artists"] == [{"name": "Fresh", "minutes": 7}]
    # A month of earlier history is too little to call anything new.
    short = Dataset(events=[ev("spotify", "track", at(2025, 12, 1), 200, "Old", "Known")] + ds.events[1:])
    assert "new_artists" not in analysis.summarize(view(short))["spotify"]


def test_steps_take_the_larger_device_per_day():
    slot = int(at(2026, 3, 1, 8).timestamp()) // 900 * 900
    late = int(at(2026, 3, 1, 23, 50).timestamp()) // 900 * 900  # 04:50 UTC on Mar 2, still Mar 1 locally
    ds = Dataset(steps={("Phone", slot): 1000, ("Watch", slot): 1100, ("Phone", late): 500})
    v = view(ds)
    assert v.steps == {date(2026, 3, 1): 1500}
    h = analysis.summarize(v)["apple_health"]
    assert h["steps"] == 1500 and h["days_with_steps"] == 1 and h["best_step_day"]["date"] == "2026-03-01"


def test_netflix_views_binge_and_profiles():
    def nf(day, hour, title, show=None, season=None, secs=2700, profile="Alex"):
        return ev("netflix", "view", at(2026, 3, day, hour), secs, title, show, group=season, profile=profile)
    ds = Dataset(events=[
        nf(8, 13, "Pilot", "Lights", "Season 1"), nf(8, 14, "Two", "Lights", "Season 1"),
        nf(8, 15, "Two", "Lights", "Season 1", secs=600),  # same episode resumed: one episode
        nf(8, 16, "Three", "Lights", "Season 1"),
        nf(9, 20, "Paper Moons", "Paper Moons", secs=5400),
        nf(9, 21, "Blip", "Lights", "Season 1", secs=20),  # under a minute: not a view
        nf(10, 17, "Nap", "Cats", "Season 3", profile="Kids"),
    ])
    s = analysis.summarize(view(ds))["netflix"]
    assert s["views"] == 6 and s["profiles"] == ["Alex", "Kids"]
    assert s["biggest_binge"] == {"date": "2026-03-08", "show": "Lights", "episodes": 3}
    assert s["top_shows"][0]["show"] == "Lights" and s["top_shows"][0]["episodes"] == 3
    only = analysis.summarize(view(ds, netflix_profile="alex"))["netflix"]
    assert only["views"] == 5 and only["profiles"] == ["Alex"]
    with pytest.raises(InputError, match="No Netflix profile"):
        view(ds, netflix_profile="Bob")


def test_moments_busiest_day_streak_night_owl():
    events = []
    for d in range(1, 6):  # five days in a row of YouTube
        events.append(ev("youtube", "video", at(2026, 4, d, 23), title="v", creator="c"))
    events += [ev("google_search", "search", at(2026, 4, 3, 1), title=f"q{i}") for i in range(4)]
    events.append(ev("youtube", "search", at(2026, 4, 3, 2), title="ignored for activity"))
    ds = Dataset(events=events)
    m = analysis.summarize(view(ds))["moments"]
    assert m["busiest_day"]["date"] == "2026-04-03" and m["busiest_day"]["total"] == 5
    assert m["longest_streaks"]["youtube"] == {"days": 5, "from": "2026-04-01", "to": "2026-04-05"}
    assert m["peak_hours"] == {"youtube": 23, "google_search": 1}
    assert m["night_owl_share"] == round(4 / 9, 3)
    assert m["night_owl_by_platform"]["youtube"] == 0


def test_longest_streak():
    d = date(2026, 1, 1)
    days = [d, d + timedelta(1), d + timedelta(5), d + timedelta(6), d + timedelta(7), d + timedelta(7)]
    assert analysis.longest_streak(days) == {"days": 3, "from": "2026-01-06", "to": "2026-01-08"}
    assert analysis.longest_streak([]) is None


def test_workout_soundtrack_needs_half_the_song_inside():
    w_start = at(2026, 5, 1, 18)
    ds = Dataset(events=[
        ev("apple_health", "workout", w_start, 1800, "Running"),
        ev("spotify", "track", w_start - timedelta(seconds=60), 200, "Mostly in", "Inside"),  # 140 of 200 s inside
        ev("spotify", "track", w_start - timedelta(seconds=150), 200, "Mostly before", "Before"),  # 50 of 200 s
        ev("spotify", "track", w_start + timedelta(minutes=10), 180, "Middle", "Inside"),
        ev("spotify", "track", w_start + timedelta(hours=2), 180, "Later", "After"),
        ev("apple_health", "workout", at(2026, 5, 3, 7), 1200, "Yoga"),
    ])
    s = analysis.workout_soundtrack(view(ds), 5)
    assert s["workouts"] == 2 and s["workouts_with_music"] == 1
    assert s["top_artists"] == [{"name": "Inside", "minutes": round((140 + 180) / 60)}]


def test_compare_uses_same_dates_and_skips_partial_histories():
    events = []
    for y in (2025, 2026):
        for m in range(1, 13):
            if y == 2026 and m > 6:
                break  # 2026 history ends in June
            events.append(ev("youtube", "video", at(y, m, 15), title="v", creator="c"))
            if y == 2025 and m == 12:
                events.append(ev("youtube", "video", at(y, m, 20), title="v", creator="c"))
    # Spotify only starts in May 2025: not comparable.
    events += [ev("spotify", "track", at(2025, 5, 1), 600, "t", "a"), ev("spotify", "track", at(2026, 1, 2), 600, "t", "a")]
    events += [ev("spotify", "track", at(2026, 6, 10), 600, "t", "a")]
    ds = Dataset(events=events)
    c = analysis.summarize(view(ds))["compared_with_previous_year"]
    assert c["year"] == 2025 and c["from"] == "01-01" and c["through"] == "06-15"
    # Only Jan–Jun 15 of 2025 is counted, so December 2025 does not inflate last year.
    assert c["changes"] == {"youtube_videos": {"this_year": 6, "last_year": 6, "change_pct": 0.0}}
    assert c["not_compared"] == ["Spotify"]


def test_partial_coverage_warning():
    ds = Dataset(events=[ev("youtube", "video", at(2026, 9, d), title="v", creator="c") for d in range(1, 20)])
    s = analysis.summarize(view(ds))
    assert s["coverage"]["youtube"]["partial"] is True
    assert any("only covers 2026-09-01 to 2026-09-19" in w for w in s["warnings"])


def test_top_items_filters():
    ds = Dataset(events=[
        ev("spotify", "track", at(2026, 3, 2, 23, 30), 200, "Late", "Owl"),
        ev("spotify", "track", at(2026, 3, 3, 1, 0), 200, "Later", "Owl"),
        ev("spotify", "track", at(2026, 3, 3, 9, 0), 200, "Morning", "Lark"),
        ev("spotify", "track", at(2026, 4, 3, 1, 0), 200, "April", "Owl"),
        ev("google_search", "search", at(2026, 3, 3), title="Weather "),
        ev("google_search", "search", at(2026, 3, 4), title="weather"),
    ])
    v = view(ds)
    r = analysis.top_items(v, "artists", 10, month=3, hour_from=22, hour_to=2)
    assert r["rows"] == [{"name": "Owl", "plays": 2, "minutes": 6.7}] and r["matching_items"] == 2
    r = analysis.top_items(v, "tracks", 10, weekday=1)  # Tuesday March 3
    assert {row["title"] for row in r["rows"]} == {"Later", "Morning"}
    r = analysis.top_items(v, "tracks", 10, contains="lark")
    assert [row["title"] for row in r["rows"]] == ["Morning"]
    assert analysis.top_items(v, "searches", 5)["rows"] == [{"query": "weather", "count": 2}]
    with pytest.raises(InputError, match="Unknown list"):
        analysis.top_items(v, "planets")
    with pytest.raises(InputError):
        analysis.top_items(v, "artists", 10, month=13)
    with pytest.raises(InputError):
        analysis.top_items(v, "artists", 10, hour_from=24)


def test_series_and_day_detail():
    ds = Dataset(events=[
        ev("spotify", "track", at(2026, 3, 2, 8), 120, "a", "x"),
        ev("spotify", "track", at(2026, 3, 2, 9), 60, "b", "x"),
        ev("youtube", "video", at(2026, 3, 2, 22), title="Clip", creator="Chan"),
        ev("netflix", "view", datetime(2026, 3, 2, 12, tzinfo=UTC), None, "Ep", "Show", local_date=date(2026, 3, 2)),
    ])
    v = view(ds)
    s = analysis.series(v, "spotify", "hour")
    assert s["unit"] == "minutes" and s["points"][8]["value"] == 2 and s["points"][9]["value"] == 1
    assert analysis.series(v, "netflix", "month")["points"] == [{"key": "2026-03", "value": 1}]
    assert analysis.series(v, "netflix", "hour")["points"][12]["value"] == 0  # date-only rows have no hour
    with pytest.raises(InputError):
        analysis.series(v, "apple_health", "hour")
    d = analysis.day_detail(ds, NY, NY_LABEL, date(2026, 3, 2))
    assert d["items"] == 4 and d["weekday"] == "Monday"
    assert [e.get("time") for e in d["events"]] == ["08:00", "09:00", "22:00", None]


def test_make_view_errors():
    ds = Dataset(events=[ev("youtube", "video", at(2026, 3, 2), title="v")])
    with pytest.raises(InputError, match="Years with data: 2026"):
        view(ds, 2019)
    with pytest.raises(InputError):
        analysis.make_view(ds, NY, NY_LABEL, start=date(2026, 3, 1))
    with pytest.raises(InputError):
        analysis.make_view(ds, NY, NY_LABEL, start=date(2026, 3, 5), end=date(2026, 3, 1))
    v = analysis.make_view(ds, NY, NY_LABEL, start=date(2026, 3, 1), end=date(2026, 3, 5))
    assert v.label == "2026-03-01 – 2026-03-05" and len(v.items) == 1
    assert analysis.make_view(ds, NY, NY_LABEL).label == "2026"  # latest year by default
