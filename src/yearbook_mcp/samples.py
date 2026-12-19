"""Realistic, entirely made-up export files for demos and tests.

Every name here is invented. The files follow the real export layouts: a Spotify extended
streaming history, a Google Takeout zip (YouTube watch and search history, Google Search
activity), a Netflix ViewingActivity.csv with two profiles, and an Apple Health export.zip
whose iPhone and Apple Watch both record the same walks (to exercise de-duplication).
"""

from __future__ import annotations

import csv
import io
import json
import random
import zipfile
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")

ARTISTS = {
    # artist: (weight by season [winter, spring, summer, autumn], tracks, album)
    "Velvet Harbor": ([5, 3, 2, 4], ["Low Tide", "Salt in the Wires", "Harbor Lights", "Paper Boats"], "Low Tide"),
    "Neon Orchard": ([1, 6, 3, 2], ["Pollen Static", "Greenhouse Radio", "April Circuit"], "Greenhouse Radio"),
    "Mira Sol": ([2, 2, 7, 2], ["Sunburn Polaroid", "Coastline", "Lemon Sky", "Heat Mirage"], "Lemon Sky"),
    "白日梦乐队": ([3, 2, 2, 5], ["晚风", "旧城", "海边的信"], "海边的信"),
    "The Quiet Engines": ([2, 2, 2, 2], ["Night Shift", "Ignition", "Low Gear"], "Ignition"),
    "Juniper Vale": ([1, 1, 1, 4], ["Amber Fields", "October Letters"], "Amber Fields"),
    "Kite Theory": ([1, 2, 3, 1], ["Updraft", "Ridge Line", "Tailwind"], "Updraft"),
}
NEW_IN_2026 = {"Mira Sol", "Kite Theory"}
PODCASTS = {"The Long Commute": ["Ep. %d: Bridges", "Ep. %d: Night Trains"], "Small Science": ["#%d Why ice floats", "#%d Clocks"]}
CHANNELS = {
    "Kitchen Physics": ["Why bread rises", "The perfect boiled egg", "Searing, explained"],
    "Trail Notes": ["5 km in the rain", "Ultralight packing", "Sunrise ridge run"],
    "Byte Sized Lab": ["Build a tiny web server", "Regex in 10 minutes", "What is a hash?"],
    "Slow Travel Diaries": ["Night train to the coast", "48 hours in a mountain town"],
    "猫咪日常": ["猫咪第一次看雪", "两只猫抢一个纸箱"],
}
YTM = {"Lo-Fi Lantern": ["Study Rain", "Late Bus"], "Mira Sol": ["Coastline", "Lemon Sky"]}
SHOWS = {
    "The Lighthouse Keepers": ["Season 1", ["Pilot", "Fog Signal", "Keeper's Log", "The Long Night", "Landfall", "Beacon"]],
    "Midnight Bakery": ["Season 2", ["Sourdough", "Proofing", "Burnt Edges", "Second Rise"]],
    "深夜食堂·新篇": ["第 1 季", ["第一夜", "第二夜", "第三夜"]],
}
MOVIES = ["Paper Moons", "The Last Ferry"]
SEARCHES = ["weather tomorrow", "how long to boil eggs", "running shoes wide feet", "sourdough starter ratio",
            "train tickets to the coast", "regex lookahead", "cat won't stop meowing at night", "5k training plan"]


def _iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _season(d: date) -> int:
    return {12: 0, 1: 0, 2: 0, 3: 1, 4: 1, 5: 1, 6: 2, 7: 2, 8: 2}.get(d.month, 3)


def _days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def spotify_history(rng: random.Random, start: date, end: date) -> list[dict]:
    records = []
    for d in _days(start, end):
        n = rng.choice([0, 4, 6, 8, 10, 14, 18]) if d.weekday() < 5 else rng.choice([4, 8, 14, 22])
        if d == date(2026, 7, 4):
            n = 40  # a summer party
        if n == 0:
            continue
        hour = rng.choice([7, 8, 8, 12, 17, 18, 21, 22])
        t = datetime(d.year, d.month, d.day, hour, rng.randrange(60), tzinfo=TZ)
        for _ in range(n):
            artists = [a for a in ARTISTS if not (a in NEW_IN_2026 and d.year < 2026)]
            weights = [ARTISTS[a][0][_season(d)] for a in artists]
            artist = rng.choices(artists, weights)[0]
            _, tracks, album = ARTISTS[artist]
            track = tracks[0] if (artist == "Mira Sol" and rng.random() < 0.5) else rng.choice(tracks)
            length = rng.randint(150_000, 260_000)
            skipped = rng.random() < 0.12
            played = rng.randint(3_000, 25_000) if skipped else length
            t += timedelta(milliseconds=played + rng.randint(0, 4000))
            records.append({
                "ts": _iso_z(t), "platform": "ios", "ms_played": played, "conn_country": "US",
                "ip_addr": "192.0.2.10", "master_metadata_track_name": track,
                "master_metadata_album_artist_name": artist, "master_metadata_album_album_name": album,
                "spotify_track_uri": f"spotify:track:{zlib.crc32((artist + '|' + track).encode()) % 10**12:012d}",
                "episode_name": None, "episode_show_name": None, "spotify_episode_uri": None,
                "audiobook_title": None, "audiobook_uri": None, "audiobook_chapter_uri": None,
                "audiobook_chapter_title": None,
                "reason_start": "trackdone", "reason_end": "fwdbtn" if skipped else "trackdone",
                "shuffle": rng.random() < 0.5, "skipped": skipped, "offline": False,
                "offline_timestamp": None, "incognito_mode": False,
            })
        if d.weekday() < 5 and rng.random() < 0.5:  # podcast on the commute
            show = rng.choice(list(PODCASTS))
            ep = rng.choice(PODCASTS[show]) % rng.randint(1, 80)
            played = rng.randint(900_000, 2_400_000)
            t2 = datetime(d.year, d.month, d.day, 8, 30, tzinfo=TZ) + timedelta(milliseconds=played)
            records.append({"ts": _iso_z(t2), "platform": "ios", "ms_played": played, "conn_country": "US",
                            "master_metadata_track_name": None, "master_metadata_album_artist_name": None,
                            "master_metadata_album_album_name": None, "episode_name": ep,
                            "episode_show_name": show, "reason_start": "clickrow", "reason_end": "endplay",
                            "shuffle": False, "skipped": None, "offline": False, "incognito_mode": False})
    # One private session, which must be left out.
    records.append({"ts": "2026-02-14T03:00:00Z", "ms_played": 200_000, "master_metadata_track_name": "Secret Song",
                    "master_metadata_album_artist_name": "Hidden Artist", "incognito_mode": True})
    records.sort(key=lambda r: r["ts"])
    return records


def runs(rng: random.Random, start: date, end: date) -> list[tuple[datetime, int, float]]:
    out = []
    for d in _days(start, end):
        if d.weekday() in (1, 3, 5) and rng.random() < 0.8:
            begin = datetime(d.year, d.month, d.day, 18 if d.weekday() != 5 else 9, 15, tzinfo=TZ)
            minutes = rng.randint(25, 55)
            out.append((begin, minutes, round(minutes / 6.2, 2)))
    return out


def workout_music(rng: random.Random, workouts) -> list[dict]:
    """Music played during runs: mostly Kite Theory and The Quiet Engines."""
    records = []
    for begin, minutes, _ in workouts:
        t = begin
        while t < begin + timedelta(minutes=minutes - 3):
            artist = rng.choices(["Kite Theory", "The Quiet Engines", "Velvet Harbor", "Mira Sol"], [3, 3, 1, 1])[0]
            if artist in NEW_IN_2026 and begin.year < 2026:
                artist = "The Quiet Engines"
            _, tracks, album = ARTISTS[artist]
            played = rng.randint(170_000, 230_000)
            t += timedelta(milliseconds=played)
            records.append({"ts": _iso_z(t), "ms_played": played, "master_metadata_track_name": rng.choice(tracks),
                            "master_metadata_album_artist_name": artist, "master_metadata_album_album_name": album,
                            "reason_end": "trackdone", "skipped": False, "incognito_mode": False})
    return records


def youtube(rng: random.Random, start: date, end: date) -> tuple[list[dict], list[dict]]:
    watches, searches = [], []
    for d in _days(start, end):
        for _ in range(rng.choice([0, 1, 2, 3, 4, 6])):
            hour = rng.choice([12, 20, 21, 22, 23, 23, 0, 0, 1])
            day = d + timedelta(days=1) if hour < 5 else d
            t = datetime(day.year, day.month, day.day, hour, rng.randrange(60), rng.randrange(60), tzinfo=TZ)
            ch = rng.choices(list(CHANNELS), [4, 3, 3, 2, 3])[0]
            title = rng.choice(CHANNELS[ch])
            watches.append({"header": "YouTube", "title": f"Watched {title}",
                            "titleUrl": f"https://www.youtube.com/watch?v={zlib.crc32(title.encode()) % 10**11:011d}",
                            "subtitles": [{"name": ch, "url": "https://www.youtube.com/channel/UC000"}],
                            "time": t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{rng.randrange(1000):03d}Z",
                            "products": ["YouTube"], "activityControls": ["YouTube watch history"]})
        if rng.random() < 0.3:
            t = datetime(d.year, d.month, d.day, 19, rng.randrange(60), tzinfo=TZ)
            artist = rng.choice(list(YTM))
            song = rng.choice(YTM[artist])
            watches.append({"header": "YouTube Music", "title": f"Watched {song}",
                            "titleUrl": f"https://music.youtube.com/watch?v={zlib.crc32(song.encode()) % 10**11:011d}",
                            "subtitles": [{"name": f"{artist} - Topic", "url": "https://www.youtube.com/channel/UC1"}],
                            "time": _iso_z(t), "products": ["YouTube"], "activityControls": ["YouTube watch history"]})
        if rng.random() < 0.15:
            t = datetime(d.year, d.month, d.day, 21, 5, tzinfo=TZ)
            watches.append({"header": "YouTube", "title": "Watched Buy the new Phone X", "titleUrl": "https://www.youtube.com/watch?v=adadadadada",
                            "time": _iso_z(t), "products": ["YouTube"], "details": [{"name": "From Google Ads"}],
                            "activityControls": ["Web & App Activity", "YouTube watch history"]})
        if rng.random() < 0.2:
            q = rng.choice(["sourdough", "trail running form", "cat videos"])
            t = datetime(d.year, d.month, d.day, 20, 10, tzinfo=TZ)
            searches.append({"header": "YouTube", "title": f"Searched for {q}",
                             "titleUrl": "https://www.youtube.com/results?search_query=" + q.replace(" ", "+"),
                             "time": _iso_z(t), "products": ["YouTube"], "activityControls": ["YouTube search history"]})
    watches.append({"header": "YouTube", "title": "Watched a video that has been removed", "time": "2026-05-01T02:00:00Z",
                    "products": ["YouTube"], "activityControls": ["YouTube watch history"]})
    watches.sort(key=lambda e: e["time"], reverse=True)  # Takeout lists newest first
    searches.sort(key=lambda e: e["time"], reverse=True)
    return watches, searches


def google_search(rng: random.Random, start: date, end: date) -> list[dict]:
    out = []
    for d in _days(start, end):
        for _ in range(rng.choice([0, 1, 2, 3, 5])):
            q = rng.choice(SEARCHES)
            t = datetime(d.year, d.month, d.day, rng.choice([8, 10, 13, 15, 21]), rng.randrange(60), tzinfo=TZ)
            out.append({"header": "Search", "title": f"Searched for {q}",
                        "titleUrl": "https://www.google.com/search?q=" + q.replace(" ", "+"),
                        "time": _iso_z(t), "products": ["Search"], "activityControls": ["Web & App Activity"]})
        if rng.random() < 0.3:
            out.append({"header": "Search", "title": "Visited Some recipe page",
                        "titleUrl": "https://www.google.com/url?q=https://example.com/recipe",
                        "time": _iso_z(datetime(d.year, d.month, d.day, 12, tzinfo=TZ)), "products": ["Search"]})
    out.sort(key=lambda e: e["time"], reverse=True)
    return out


def netflix_csv(rng: random.Random, start: date, end: date) -> str:
    rows = []

    def add(profile, begin: datetime, secs: int, title: str, supplemental: str = ""):
        h, rem = divmod(secs, 3600)
        rows.append([profile, begin.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                     f"{h:02d}:{rem // 60:02d}:{rem % 60:02d}", "", title, supplemental, "Smart TV", "00:40:00",
                     "Not latest view", "US (United States)"])

    for d in _days(start, end):
        if d.weekday() == 4 and rng.random() < 0.7:
            show = rng.choice(list(SHOWS))
            season, eps = SHOWS[show]
            sep = "：" if show.startswith("深夜") else ": "
            add("Alex", datetime(d.year, d.month, d.day, 21, 0, tzinfo=TZ), rng.randint(1500, 2900),
                f"{show}{sep}{season}{sep}{rng.choice(eps)}")
            add("Alex", datetime(d.year, d.month, d.day, 20, 58, tzinfo=TZ), 45, f"{show}{sep}{season}", "TRAILER")
        if d.weekday() == 6 and rng.random() < 0.2:
            add("Alex", datetime(d.year, d.month, d.day, 15, 0, tzinfo=TZ), rng.randint(5400, 7200), rng.choice(MOVIES))
        if rng.random() < 0.15:
            add("Kids", datetime(d.year, d.month, d.day, 17, 0, tzinfo=TZ), 1300, "Cartoon Cats: Season 3: The Big Nap")
    binge = datetime(2026, 3, 8, 13, 0, tzinfo=TZ)
    for i, ep in enumerate(SHOWS["The Lighthouse Keepers"][1]):
        add("Alex", binge + timedelta(minutes=50 * i), 2700, f"The Lighthouse Keepers: Season 1: {ep}")
    rows.sort(key=lambda r: r[1], reverse=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["Profile Name", "Start Time", "Duration", "Attributes", "Title", "Supplemental Video Type",
                "Device Type", "Bookmark", "Latest Bookmark", "Country"])
    w.writerows(rows)
    return buf.getvalue()


_HEALTH_HEAD = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE HealthData [
<!-- HealthKit Export Version: 14 -->
<!ELEMENT HealthData (ExportDate,Me,(Record|Correlation|Workout|ActivitySummary|ClinicalRecord)*)>
<!ATTLIST HealthData
  locale CDATA #REQUIRED
>
<!ELEMENT Record ((MetadataEntry|HeartRateVariabilityMetadataList)*)>
<!ATTLIST Record
  type          CDATA #REQUIRED
  unit          CDATA #IMPLIED
  value         CDATA #IMPLIED
  sourceName    CDATA #REQUIRED
  startDate     CDATA #REQUIRED
  endDate       CDATA #REQUIRED
>
]>
<HealthData locale="en_US">
 <ExportDate value="2026-12-15 09:00:00 -0500"/>
 <Me HKCharacteristicTypeIdentifierDateOfBirth="" HKCharacteristicTypeIdentifierBiologicalSex="HKBiologicalSexNotSet"/>
"""


def _hdate(dt: datetime) -> str:
    return dt.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S %z")


def health_xml(rng: random.Random, start: date, end: date, workouts) -> str:
    parts = [_HEALTH_HEAD]
    for d in _days(start, end):
        base = rng.randint(3000, 9000) + (3000 if d.weekday() >= 5 else 0)
        for hour, share in ((8, 0.25), (12, 0.25), (17, 0.3), (20, 0.2)):
            t = datetime(d.year, d.month, d.day, hour, 0, tzinfo=TZ)
            phone = round(base * share)
            watch = round(phone * rng.uniform(0.95, 1.08))  # the Watch saw the same walk
            for src, val in (("Alex's iPhone", phone), ("Alex's Apple Watch", watch)):
                parts.append(f' <Record type="HKQuantityTypeIdentifierStepCount" sourceName="{src}" unit="count" '
                             f'creationDate="{_hdate(t)}" startDate="{_hdate(t)}" endDate="{_hdate(t + timedelta(minutes=10))}" value="{val}"/>\n')
        if d.day == 1:
            parts.append(f' <Record type="HKQuantityTypeIdentifierBodyMass" sourceName="Scale" unit="kg" startDate="{_hdate(datetime(d.year, d.month, d.day, 7, tzinfo=TZ))}" endDate="{_hdate(datetime(d.year, d.month, d.day, 7, tzinfo=TZ))}" value="70"/>\n')
    for i, (begin, minutes, km) in enumerate(workouts):
        end_t = begin + timedelta(minutes=minutes)
        if i % 2:  # newer export style: distance and energy in WorkoutStatistics
            parts.append(f' <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="{minutes}" durationUnit="min" '
                         f'sourceName="Alex\'s Apple Watch" startDate="{_hdate(begin)}" endDate="{_hdate(end_t)}">\n'
                         f'  <WorkoutStatistics type="HKQuantityTypeIdentifierDistanceWalkingRunning" startDate="{_hdate(begin)}" endDate="{_hdate(end_t)}" sum="{km}" unit="km"/>\n'
                         f'  <WorkoutStatistics type="HKQuantityTypeIdentifierActiveEnergyBurned" startDate="{_hdate(begin)}" endDate="{_hdate(end_t)}" sum="{minutes * 10}" unit="kcal"/>\n'
                         ' </Workout>\n')
        else:  # older style: totals as attributes
            parts.append(f' <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="{minutes}" durationUnit="min" '
                         f'totalDistance="{km}" totalDistanceUnit="km" totalEnergyBurned="{minutes * 10}" totalEnergyBurnedUnit="kcal" '
                         f'sourceName="Alex\'s Apple Watch" startDate="{_hdate(begin)}" endDate="{_hdate(end_t)}"/>\n')
    parts.append(f' <Workout workoutActivityType="HKWorkoutActivityTypeTraditionalStrengthTraining" duration="40" durationUnit="min" '
                 f'sourceName="Alex\'s Apple Watch" startDate="{_hdate(datetime(2026, 9, 2, 7, tzinfo=TZ))}" endDate="{_hdate(datetime(2026, 9, 2, 7, 40, tzinfo=TZ))}"/>\n')
    parts.append("</HealthData>\n")
    return "".join(parts)


def write_samples(out_dir: str | Path, seed: int = 2026) -> list[Path]:
    """Write a full set of sample exports and return the paths to pass to the tools."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    start, end = date(2025, 7, 1), date(2026, 12, 12)
    work = runs(rng, start, end)
    sp = spotify_history(rng, start, end) + workout_music(rng, work)
    sp.sort(key=lambda r: r["ts"])
    sp_dir = out / "Spotify Extended Streaming History"
    sp_dir.mkdir(exist_ok=True)
    half = len(sp) // 2
    (sp_dir / "Streaming_History_Audio_2025-2026_0.json").write_text(json.dumps(sp[:half], ensure_ascii=False, indent=1), encoding="utf-8")
    (sp_dir / "Streaming_History_Audio_2026_1.json").write_text(json.dumps(sp[half:], ensure_ascii=False, indent=1), encoding="utf-8")
    (sp_dir / "ReadMeFirst_ExtendedStreamingHistory.pdf.txt").write_text("not an export", encoding="utf-8")

    watches, yt_searches = youtube(rng, start, end)
    takeout = out / "takeout-20261215T090000Z-001.zip"
    with zipfile.ZipFile(takeout, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Takeout/YouTube and YouTube Music/history/watch-history.json", json.dumps(watches, ensure_ascii=False, indent=2))
        z.writestr("Takeout/YouTube and YouTube Music/history/search-history.json", json.dumps(yt_searches, ensure_ascii=False, indent=2))
        z.writestr("Takeout/My Activity/Search/MyActivity.json", json.dumps(google_search(rng, start, end), ensure_ascii=False, indent=2))
        z.writestr("Takeout/archive_browser.html", "<html><body>Archive overview</body></html>")
    (out / "netflix").mkdir(exist_ok=True)
    (out / "netflix" / "ViewingActivity.csv").write_text(netflix_csv(rng, start, end), encoding="utf-8")
    health = out / "export.zip"
    with zipfile.ZipFile(health, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("apple_health_export/export.xml", health_xml(rng, start, end, work))
        z.writestr("apple_health_export/export_cda.xml", "<?xml version=\"1.0\"?><ClinicalDocument/>")
    return [out]
