import io
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from yearbook_mcp.errors import InputError
from yearbook_mcp.sources import apple_health, google, netflix, spotify
from yearbook_mcp.timeutil import parse_timestamp, resolve_timezone, to_local

UTC = timezone.utc


# ----------------------------------------------------------------------------------- timestamps


@pytest.mark.parametrize("text,expected", [
    ("2026-03-01T12:00:00Z", datetime(2026, 3, 1, 12, tzinfo=UTC)),
    ("2026-03-01T12:00:00.123Z", datetime(2026, 3, 1, 12, 0, 0, 123000, tzinfo=UTC)),
    ("2026-03-01T12:00:00.1234567Z", datetime(2026, 3, 1, 12, 0, 0, 123456, tzinfo=UTC)),
    ("2026-03-01 12:00", datetime(2026, 3, 1, 12, tzinfo=UTC)),  # Spotify account data: UTC
    ("2026-03-01 08:00:00 -0500", datetime(2026, 3, 1, 13, tzinfo=UTC)),  # Apple Health
    ("2026-03-01T20:00:00+08:00", datetime(2026, 3, 1, 12, tzinfo=UTC)),
    ("2026-03-01 21:03:29", datetime(2026, 3, 1, 21, 3, 29, tzinfo=UTC)),  # Netflix: UTC
])
def test_parse_timestamp(text, expected):
    assert parse_timestamp(text) == expected


@pytest.mark.parametrize("bad", ["", "yesterday", "2026-13-01T00:00:00Z", "01/03/2026 12:00"])
def test_parse_timestamp_rejects(bad):
    with pytest.raises(ValueError):
        parse_timestamp(bad)


def test_resolve_timezone():
    tz, label, warn = resolve_timezone("America/New_York")
    assert label == "America/New_York" and warn is None
    assert to_local(datetime(2026, 7, 1, 3, tzinfo=UTC), tz).date() == date(2026, 6, 30)
    tz, label, _ = resolve_timezone("+05:45")
    assert label == "UTC+05:45" and tz.utcoffset(None) == timedelta(hours=5, minutes=45)
    assert resolve_timezone("UTC")[1] == "UTC"
    with pytest.raises(InputError, match="Unknown timezone"):
        resolve_timezone("Mars/Olympus")
    with pytest.raises(InputError):
        resolve_timezone("+15:00")
    # Naive datetimes are already wall-clock times.
    ny = resolve_timezone("America/New_York")[0]
    assert to_local(datetime(2026, 1, 1, 9), ny).hour == 9


# ------------------------------------------------------------------------------------- spotify


def test_spotify_extended_kinds_and_filters():
    recs = [
        {"ts": "2026-01-01T10:03:20Z", "ms_played": 200000, "master_metadata_track_name": "Song",
         "master_metadata_album_artist_name": "Artist", "master_metadata_album_album_name": "Album",
         "reason_end": "trackdone", "skipped": None, "incognito_mode": False},
        {"ts": "2026-01-01T11:00:00Z", "ms_played": 5000, "master_metadata_track_name": "Song",
         "master_metadata_album_artist_name": "Artist", "reason_end": "fwdbtn"},
        {"ts": "2026-01-01T12:00:00Z", "ms_played": 1800000, "master_metadata_track_name": None,
         "episode_name": "Ep 1", "episode_show_name": "Show"},
        {"ts": "2026-01-01T13:00:00Z", "ms_played": 600000, "audiobook_title": "Book", "audiobook_chapter_title": "Ch 1"},
        {"ts": "2026-01-01T14:00:00Z", "ms_played": 100000, "master_metadata_track_name": "Hidden", "incognito_mode": True},
        {"ts": "2026-01-01T15:00:00Z", "ms_played": 100000},  # no metadata
        {"ts": "not a date", "ms_played": 1},
        {"ts": "2026-01-01T15:00:00Z", "ms_played": -5, "master_metadata_track_name": "X"},
        "garbage",
    ]
    c = spotify.Counters()
    evs = spotify.parse_extended(recs, "f", c)
    assert [e.kind for e in evs] == ["track", "track", "podcast", "audiobook"]
    song = evs[0]
    assert song.start == datetime(2026, 1, 1, 10, 0, tzinfo=UTC)  # ts is the end of the stream
    assert song.seconds == 200 and song.creator == "Artist" and song.group == "Album" and not song.skipped
    assert evs[1].skipped
    assert evs[2].title == "Ep 1" and evs[2].creator == "Show"
    assert evs[3].creator == "Book" and evs[3].title == "Ch 1"
    assert (c.private, c.unknown, c.bad) == (1, 1, 3)


def test_spotify_account_data():
    recs = [
        {"endTime": "2026-02-01 10:05", "artistName": "A", "trackName": "T", "msPlayed": 300000},
        {"endTime": "2026-02-01 11:00", "podcastName": "P", "episodeName": "E", "msPlayed": 60000},
        {"endTime": "2026-02-01 11:00", "artistName": "A", "trackName": "", "msPlayed": 60000},
    ]
    c = spotify.Counters()
    evs = spotify.parse_account(recs, "f", c)
    assert [(e.kind, e.title, e.creator) for e in evs] == [("track", "T", "A"), ("podcast", "E", "P")]
    assert evs[0].start == datetime(2026, 2, 1, 10, 0, tzinfo=UTC)
    assert c.unknown == 1


def test_spotify_sniff():
    assert spotify.sniff(b'[{"ts":"2026","ms_played":1}]') == "spotify-extended"
    assert spotify.sniff(b'[\n {"endTime": "x", "msPlayed": 1}]') == "spotify-account"
    assert spotify.sniff(b'{"username": "x"}') is None
    assert spotify.sniff(b"[]") is None


# -------------------------------------------------------------------------------------- google


@pytest.mark.parametrize("url,expected", [
    ("https://www.youtube.com/watch?v=abc", ("video", None)),
    ("https://youtube.com/shorts/abc", ("video", None)),
    ("https://music.youtube.com/watch?v=abc", ("song", None)),
    ("https://www.youtube.com/results?search_query=cat+videos", ("yt_search", "cat videos")),
    ("https://www.google.com/search?q=weather+tomorrow", ("search", "weather tomorrow")),
    ("https://www.google.co.uk/search?q=tea", ("search", "tea")),
    ("https://www.google.com.hk/search?q=%E5%A4%A9%E6%B0%94", ("search", "天气")),
    ("https://www.google.com/url?q=https://example.com", (None, None)),
    ("https://www.youtube.com/channel/UC1", (None, None)),
    ("https://notgoogle.example/search?q=x", (None, None)),
    (None, (None, None)),
])
def test_classify_url(url, expected):
    assert google.classify_url(url) == expected


def _learn(titles):
    channels = [f"Channel {i % 7}" for i in range(len(titles))]
    return google.learn_prefix(titles, channels)


def test_learn_prefix_any_language():
    assert _learn([f"Has visto Vídeo {i}" for i in range(30)]) == "Has visto "
    # Unknown language: learned from the file. Titles from one channel share words, but the
    # titles of different channels share only the verb.
    titles = [f"Gekeken: {['Het', 'De', 'Een', 'Mijn', 'Onze', 'Zo', 'Wat'][i % 7]} filmpje {i}" for i in range(30)]
    assert _learn(titles) == "Gekeken: "
    # CJK without a space after the verb.
    assert _learn([f"观看了{'猫狗鱼鸟虎龙马'[i % 7]}视频{i}" for i in range(30)]) == "观看了"
    # Every title shares a first word: the known prefix wins and "The" stays in the title.
    assert _learn([f"Watched The Show {i}" for i in range(30)]) == "Watched "
    # Too few channels to learn from: fall back to the known list.
    assert google.learn_prefix(["Watched a", "Watched b"]) == "Watched "
    assert google.learn_prefix([f"观看了{x}" for x in "猫狗"]) == "观看了"
    assert google.learn_prefix([f"Mystery {x}" for x in "ab"]) == ""
    assert google.learn_prefix([]) == ""


def _yt(title, url, when, channel=None, header="YouTube", **extra):
    e = {"header": header, "title": title, "time": when, "products": ["YouTube"]}
    if url:
        e["titleUrl"] = url
    if channel:
        e["subtitles"] = [{"name": channel, "url": "https://www.youtube.com/channel/UC"}]
    e.update(extra)
    return e


def test_takeout_json_watch_history():
    entries = [_yt(f"Watched Clip {i}", f"https://www.youtube.com/watch?v={i}", "2026-03-01T12:00:00Z", "Chan")
               for i in range(3)]
    entries += [
        _yt("Watched Song", "https://music.youtube.com/watch?v=s", "2026-03-01T13:00:00Z", "Singer - Topic", header="YouTube Music"),
        _yt("Watched Ad", "https://www.youtube.com/watch?v=ad", "2026-03-01T14:00:00Z", details=[{"name": "From Google Ads"}]),
        _yt("Watched a video that has been removed", None, "2026-03-01T15:00:00Z"),
        _yt("Searched for cats", "https://www.youtube.com/results?search_query=cats", "2026-03-01T16:00:00Z"),
        {"header": "YouTube", "title": "Subscribed to X", "titleUrl": "https://www.youtube.com/channel/UC", "time": "2026-03-01T16:00:00Z"},
        {"title": "no time"},
    ]
    c = google.Counters()
    evs = google.parse_activity_json(entries, "f", c)
    kinds = [(e.platform, e.kind, e.title, e.creator) for e in evs]
    assert ("youtube", "video", "Clip 0", "Chan") in kinds
    assert ("youtube_music", "song", "Song", "Singer") in kinds
    assert ("youtube", "video", None, None) in kinds  # removed video still counts as a watch
    assert ("youtube", "search", "cats", None) in kinds
    assert c.ads == 1 and c.other == 1 and c.bad == 1
    assert len(evs) == 6


def test_takeout_json_search_uses_link_not_words():
    entries = [
        {"header": "Suche", "title": "Gesucht nach: wetter morgen", "titleUrl": "https://www.google.de/search?q=wetter+morgen",
         "time": "2026-05-01T08:00:00Z", "products": ["Suche"]},
        {"header": "Search", "title": "Visited Example", "titleUrl": "https://www.google.com/url?q=https://example.com",
         "time": "2026-05-01T08:01:00Z", "products": ["Search"]},
    ]
    c = google.Counters()
    evs = google.parse_activity_json(entries, "f", c)
    assert [(e.platform, e.title) for e in evs] == [("google_search", "wetter morgen")]
    assert c.other == 1


@pytest.mark.parametrize("text,expected", [
    ("Dec 1, 2026, 9:00:01 PM EST", datetime(2026, 12, 2, 2, 0, 1, tzinfo=UTC)),
    ("Dec 1, 2026, 9:00:01\u202fPM EST", datetime(2026, 12, 2, 2, 0, 1, tzinfo=UTC)),
    ("Jul 4, 2026, 12:30:00 AM PDT", datetime(2026, 7, 4, 7, 30, tzinfo=UTC)),
    ("1 Dec 2026, 21:00:01 GMT", datetime(2026, 12, 1, 21, 0, 1, tzinfo=UTC)),
    ("2026年12月1日 21:00:01 GMT+08:00", datetime(2026, 12, 1, 13, 0, 1, tzinfo=UTC)),
    ("2026年12月1日 下午9:00:01 GMT+08:00", datetime(2026, 12, 1, 13, 0, 1, tzinfo=UTC)),
    ("2026-12-01 21:00:01 UTC+1", datetime(2026, 12, 1, 20, 0, 1, tzinfo=UTC)),
])
def test_html_dates(text, expected):
    assert google.parse_html_date(text) == expected


def test_html_dates_ambiguous_zone_kept_as_wall_clock():
    got = google.parse_html_date("Mar 3, 2026, 10:00:00 AM CST")  # CST: US Central or China
    assert got == datetime(2026, 3, 3, 10, 0) and got.tzinfo is None
    assert google.parse_html_date("3. März 2026, 10:00:00 MEZ") is None
    assert google.parse_html_date("Feb 30, 2026, 10:00:00 AM EST") is None


HTML_CELL = ('<div class="outer-cell mdl-cell mdl-cell--12-col mdl-shadow--2dp"><div class="mdl-grid">'
             '<div class="header-cell mdl-cell mdl-cell--12-col"><p class="mdl-typography--title">{header}<br></p></div>'
             '<div class="content-cell mdl-cell mdl-cell--6-col mdl-typography--body-1">{body}</div>'
             '<div class="content-cell mdl-cell mdl-cell--6-col mdl-typography--body-1 mdl-typography--text-right"></div>'
             '<div class="content-cell mdl-cell mdl-cell--12-col mdl-typography--caption"><b>Products:</b><br>&emsp;YouTube<br>{caption}</div>'
             '</div></div>')


def _cell(body, header="YouTube", caption=""):
    return HTML_CELL.format(header=header, body=body, caption=caption)


def test_takeout_html():
    doc = "<html><body><div class=\"mdl-grid\">" + "".join([
        _cell('Watched\xa0<a href="https://www.youtube.com/watch?v=1">Tom &amp; Jerry &lt;3</a><br>'
              '<a href="https://www.youtube.com/channel/UC1">Cartoons</a><br>Mar 1, 2026, 7:00:00 PM EST<br>'),
        _cell('观看了 <a href="https://www.youtube.com/watch?v=2">猫</a><br><a href="https://www.youtube.com/channel/UC2">猫频道</a><br>2026年3月2日 20:00:00 GMT+08:00<br>'),
        _cell('Watched <a href="https://www.youtube.com/watch?v=3">Ad</a><br>Mar 1, 2026, 7:00:00 PM EST<br>',
              caption="<b>Details:</b><br>&emsp;From Google Ads<br>"),
        _cell('Watched <a href="https://music.youtube.com/watch?v=4">Tune</a><br><a href="https://x">Band - Topic</a><br>Mar 1, 2026, 8:00:00 PM EST<br>',
              header="YouTube Music"),
        _cell('Watched a video that has been removed<br>Mar 1, 2026, 9:00:00 PM EST<br>'),
        _cell('Searched for <a href="https://www.google.com/search?q=rain+boots">rain boots</a><br>Mar 1, 2026, 9:30:00 PM EST<br>', header="Search"),
        _cell('Watched <a href="https://www.youtube.com/watch?v=5">Odd date</a><br>1. März 2026<br>'),
    ]) + "</div></body></html>"
    c = google.Counters()
    evs = google.parse_activity_html(doc, "f", c)
    got = [(e.platform, e.kind, e.title, e.creator) for e in evs]
    assert got == [
        ("youtube", "video", "Tom & Jerry <3", "Cartoons"),
        ("youtube", "video", "猫", "猫频道"),
        ("youtube_music", "song", "Tune", "Band"),
        ("youtube", "video", None, None),
        ("google_search", "search", "rain boots", None),
    ]
    assert evs[0].start == datetime(2026, 3, 2, 0, 0, tzinfo=UTC)
    assert evs[1].start == datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
    assert c.ads == 1 and c.unparsed_dates == 1


# ------------------------------------------------------------------------------------- netflix


@pytest.mark.parametrize("title,expected", [
    ("The Crown: Season 3: Aberfan", ("The Crown", "Season 3", "Aberfan")),
    ("Narcos: Mexico: Season 1: Episode 2", ("Narcos: Mexico", "Season 1", "Episode 2")),
    ("Stranger Things: Stranger Things 4: Chapter One: The Hellfire Club",
     ("Stranger Things", "Stranger Things 4", "Chapter One: The Hellfire Club")),
    ("Squid Game: Limited Series: Red Light, Green Light", ("Squid Game", "Limited Series", "Red Light, Green Light")),
    ("怪奇物语：第 4 季：第一章：地狱火俱乐部", ("怪奇物语", "第 4 季", "第一章：地狱火俱乐部")),
    ("Dark: Season 1", ("Dark", "Season 1", None)),
    ("Spider-Man: Into the Spider-Verse", ("Spider-Man: Into the Spider-Verse", None, None)),
    ("Inception", ("Inception", None, None)),
])
def test_netflix_split_title(title, expected):
    assert netflix.split_title(title) == expected


FULL_HEADER = "Profile Name,Start Time,Duration,Attributes,Title,Supplemental Video Type,Device Type,Bookmark,Latest Bookmark,Country\n"


def test_netflix_full():
    text = FULL_HEADER + (
        'Alex,2026-03-08 18:00:00,00:45:00,,The Show: Season 1: Pilot,,TV,00:45:00,00:45:00,US (United States)\n'
        'Alex,2026-03-08 17:58:00,00:00:40,,The Show: Season 1,TRAILER,TV,00:00:40,00:00:40,US (United States)\n'
        'Kids,2026-03-09 15:00:00,01:30:05,,Paper Moons,,TV,01:30:05,Not latest view,US (United States)\n'
        'Alex,bad date,00:10:00,,X,,TV,,,\n'
    )
    c = netflix.Counters()
    evs = netflix.parse_full(text, "f", c)
    assert [(e.creator, e.group, e.title, e.seconds, e.profile) for e in evs] == [
        ("The Show", "Season 1", "Pilot", 2700, "Alex"),
        ("Paper Moons", None, "Paper Moons", 5405, "Kids"),
    ]
    assert evs[0].start == datetime(2026, 3, 8, 18, tzinfo=UTC)
    assert c.supplemental == 1 and c.bad == 1 and set(c.profiles) == {"Alex", "Kids"}


def test_netflix_simple_date_order_from_row_order():
    # Newest first. Read as day/month these dates go backwards in time; as month/day they don't.
    text = 'Title,Date\n"Show: Season 1: Three","3/10/26"\n"Show: Season 1: Two","3/9/26"\n"Show: Season 1: One","2/11/26"\n'
    c = netflix.Counters()
    evs = netflix.parse_simple(text, "f", c)
    assert c.date_order == "mdy" and not c.ambiguous_dates
    assert [e.local_date for e in evs] == [date(2026, 3, 10), date(2026, 3, 9), date(2026, 2, 11)]
    assert not evs[0].precise
    text = 'Title,Date\nA,10/03/2026\nB,09/03/2026\nC,11/02/2026\n'
    c = netflix.Counters()
    evs = netflix.parse_simple(text, "f", c)
    assert c.date_order == "dmy"
    assert [e.local_date for e in evs] == [date(2026, 3, 10), date(2026, 3, 9), date(2026, 2, 11)]
    c = netflix.Counters()
    evs = netflix.parse_simple("\ufeffTitle,Date\nA,2026/3/10\nB,2026/3/9\n", "f", c)
    assert c.date_order == "ymd" and evs[0].local_date == date(2026, 3, 10)
    c = netflix.Counters()
    netflix.parse_simple("Title,Date\nA,3/3/26\n", "f", c)
    assert c.ambiguous_dates and c.date_order == "mdy"
    c = netflix.Counters()
    netflix.parse_simple("Title,Date\nA,25/12/26\n", "f", c)  # only day/month is possible
    assert c.date_order == "dmy" and not c.ambiguous_dates


def test_netflix_sniff():
    assert netflix.sniff(FULL_HEADER.encode()) == "netflix-full"
    assert netflix.sniff('\ufeff"Title","Date"\n'.encode()) == "netflix-simple"
    assert netflix.sniff(b"a,b\n") is None


# --------------------------------------------------------------------------------- apple health

HEALTH = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE HealthData [
<!ELEMENT HealthData (ExportDate,Me,(Record|Correlation|Workout)*)>
<!ATTLIST HealthData locale CDATA #REQUIRED>
]>
<HealthData locale="en_US">
 <ExportDate value="2026-12-15 09:00:00 -0500"/>
 <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Phone" unit="count" startDate="2026-03-01 08:00:00 -0500" endDate="2026-03-01 08:10:00 -0500" value="1000"/>
 <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Watch" unit="count" startDate="2026-03-01 08:00:00 -0500" endDate="2026-03-01 08:10:00 -0500" value="1100"/>
 <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Phone" unit="count" startDate="2026-03-01 08:07:00 -0500" endDate="2026-03-01 08:12:00 -0500" value="50"/>
 <Record type="HKQuantityTypeIdentifierHeartRate" sourceName="Watch" unit="count/min" startDate="2026-03-01 08:00:00 -0500" endDate="2026-03-01 08:00:00 -0500" value="80"/>
 <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Phone" startDate="bad" endDate="bad" value="5"/>
 <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="30" durationUnit="min" totalDistance="3.1" totalDistanceUnit="mi" totalEnergyBurned="1255" totalEnergyBurnedUnit="kJ" sourceName="Watch" startDate="2026-03-01 18:00:00 -0500" endDate="2026-03-01 18:30:00 -0500"/>
 <Workout workoutActivityType="HKWorkoutActivityTypeTraditionalStrengthTraining" sourceName="Watch" startDate="2026-03-02 07:00:00 -0500" endDate="2026-03-02 07:40:00 -0500">
  <WorkoutStatistics type="HKQuantityTypeIdentifierActiveEnergyBurned" sum="200" unit="kcal"/>
  <MetadataEntry key="HKIndoorWorkout" value="1"/>
 </Workout>
 <Workout workoutActivityType="HKWorkoutActivityTypeCycling" duration="1" durationUnit="hr" sourceName="Watch" startDate="2026-03-03 07:00:00 -0500" endDate="2026-03-03 08:00:00 -0500">
  <WorkoutStatistics type="HKQuantityTypeIdentifierDistanceCycling" sum="20000" unit="m"/>
 </Workout>
</HealthData>
"""


def test_apple_health_steps_and_workouts():
    steps: dict = {}
    c = apple_health.Counters()
    evs = apple_health.parse(io.BytesIO(HEALTH.encode()), "export.xml", steps, c)
    assert c.step_records == 3 and c.bad == 1 and c.sources == {"Phone", "Watch"}
    slot = int(datetime(2026, 3, 1, 13, 0, tzinfo=UTC).timestamp())
    assert steps == {("Phone", slot): 1050.0, ("Watch", slot): 1100.0}
    run, lift, ride = evs
    assert run.title == "Running" and run.seconds == 1800
    assert run.distance_km == pytest.approx(3.1 * 1.609344) and run.energy_kcal == pytest.approx(300, abs=0.1)
    assert lift.title == "Traditional Strength Training" and lift.seconds == 2400 and lift.energy_kcal == 200
    assert lift.distance_km is None
    assert ride.seconds == 3600 and ride.distance_km == pytest.approx(20)


def test_apple_health_refuses_entity_bombs():
    bomb = ('<?xml version="1.0"?><!DOCTYPE HealthData [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
            '<HealthData><Record type="x" value="&b;"/></HealthData>')
    with pytest.raises(Exception, match="(?i)entit"):
        apple_health.parse(io.BytesIO(bomb.encode()), "x", {}, apple_health.Counters())


def test_workout_names():
    assert apple_health.workout_name("HKWorkoutActivityTypeHighIntensityIntervalTraining") == "High Intensity Interval Training"
    assert apple_health.workout_name("") == "Workout"


def test_json_dump_of_events_is_plain():
    # Events are plain data: nothing in them that a JSON encoder would choke on once converted.
    c = spotify.Counters()
    e = spotify.parse_extended([{"ts": "2026-01-01T00:00:00Z", "ms_played": 1000, "master_metadata_track_name": "a"}], "f", c)[0]
    json.dumps({"t": e.title, "s": e.seconds})
