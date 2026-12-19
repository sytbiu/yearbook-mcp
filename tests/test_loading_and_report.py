import json
import re
import zipfile
from pathlib import Path

import pytest

from yearbook_mcp import api, report
from yearbook_mcp.errors import InputError
from yearbook_mcp.samples import write_samples
from yearbook_mcp.sources import load

EXT = [{"ts": "2026-02-01T10:00:00Z", "ms_played": 200000, "master_metadata_track_name": "Song",
        "master_metadata_album_artist_name": "Artist", "master_metadata_album_album_name": "Album"}]
ACC = [{"endTime": "2026-02-01 10:00", "artistName": "Artist", "trackName": "Song", "msPlayed": 200000}]


def watch(title, n=1):
    return [{"header": "YouTube", "title": f"Watched {title} {i}", "titleUrl": f"https://www.youtube.com/watch?v={i}",
             "subtitles": [{"name": "Chan", "url": "u"}], "time": f"2026-02-0{1 + i % 5}T10:00:00Z",
             "products": ["YouTube"]} for i in range(n)]


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    return [str(p) for p in write_samples(folder)]


def test_recognises_files_by_content_inside_zips_and_translated_folders(tmp_path):
    z = tmp_path / "takeout-001.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Takeout/YouTube 和 YouTube Music/历史记录/观看记录.json", json.dumps(watch("Clip", 3)))
        f.writestr("Takeout/archive_browser.html", "<html></html>")
        f.writestr("__MACOSX/._junk.json", "x")
    (tmp_path / "notes.json").write_text('{"a": 1}')
    (tmp_path / "bom.json").write_bytes("\ufeff".encode() + json.dumps(EXT).encode())
    ds = load([str(tmp_path)])
    by_name = {f.name: f for f in ds.files}
    assert by_name["takeout-001.zip › Takeout/YouTube 和 YouTube Music/历史记录/观看记录.json"].events == 3
    assert by_name["takeout-001.zip › Takeout/archive_browser.html"].status == "ignored"
    assert by_name["notes.json"].status == "ignored"
    assert by_name["bom.json"].fmt == "spotify-extended"
    assert not any("__MACOSX" in n for n in by_name)
    assert len(ds.events) == 4


def test_prefers_richer_copies_and_drops_duplicates(tmp_path):
    (tmp_path / "Streaming_History_Audio_2026.json").write_text(json.dumps(EXT))
    (tmp_path / "StreamingHistory_music_0.json").write_text(json.dumps(ACC))
    (tmp_path / "copy").mkdir()
    (tmp_path / "copy" / "Streaming_History_Audio_2026.json").write_text(json.dumps(EXT))
    (tmp_path / "watch-history.json").write_text(json.dumps(watch("Clip", 2)))
    (tmp_path / "watch-history.html").write_text(
        '<div class="outer-cell mdl-cell"><p class="mdl-typography--title">YouTube<br></p>'
        '<div class="content-cell mdl-cell mdl-typography--body-1">Watched <a href="https://www.youtube.com/watch?v=0">Clip 0</a>'
        '<br>Feb 1, 2026, 5:00:00 AM EST<br></div></div>')
    ds = load([str(tmp_path)])
    status = {f.name: (f.status, f.note) for f in ds.files}
    assert status["StreamingHistory_music_0.json"][0] == "skipped"
    assert status["watch-history.html"][0] == "skipped"
    assert status["copy/Streaming_History_Audio_2026.json"][0] == "skipped"
    assert "duplicates" in status["copy/Streaming_History_Audio_2026.json"][1]
    assert sum(e.platform == "spotify" for e in ds.events) == 1
    assert sum(e.platform == "youtube" for e in ds.events) == 2


def test_only_the_newest_health_export_is_used(tmp_path):
    def health(day, value):
        return ('<?xml version="1.0"?><HealthData locale="en_US">'
                f'<Record type="HKQuantityTypeIdentifierStepCount" sourceName="P" startDate="2026-03-{day:02d} 08:00:00 -0500" '
                f'endDate="2026-03-{day:02d} 08:10:00 -0500" value="{value}"/></HealthData>')
    for name, day in (("old", 1), ("new", 9)):
        with zipfile.ZipFile(tmp_path / f"{name}.zip", "w") as z:
            z.writestr("apple_health_export/export.xml", health(day, 100 * day))
    ds = load([str(tmp_path)])
    assert sum(ds.steps.values()) == 900
    assert {f.name.split(" ")[0]: f.status for f in ds.files} == {"new.zip": "used", "old.zip": "skipped"}


def test_nothing_found_and_bad_paths(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    with pytest.raises(InputError, match="No supported activity data"):
        load([str(tmp_path)])
    with pytest.raises(InputError, match="Path not found"):
        load([str(tmp_path / "missing")])
    bad = tmp_path / "broken.zip"
    bad.write_text("not a zip")
    with pytest.raises(InputError, match="not a readable zip"):
        load([str(bad)])


def test_corrupt_file_is_reported_not_fatal(tmp_path):
    (tmp_path / "Streaming_History_Audio_2026.json").write_text('[{"ts": "2026-01-01T00:00:00Z", "ms_played": 5, ')
    (tmp_path / "ok.json").write_text(json.dumps(EXT))
    ds = load([str(tmp_path)])
    st = {f.name: f.status for f in ds.files}
    assert st["Streaming_History_Audio_2026.json"] == "error" and st["ok.json"] == "used"


# ---------------------------------------------------------------------------------- end to end


def test_samples_tell_the_intended_story(samples):
    s = api.year_in_review(samples, 2026, "America/New_York", netflix_profile="Alex")
    assert s["platforms"] == ["Spotify", "YouTube", "YouTube Music", "Netflix", "Google Search", "Apple Health"]
    assert s["netflix"]["biggest_binge"] == {"date": "2026-03-08", "show": "The Lighthouse Keepers", "episodes": 6}
    assert {a["name"] for a in s["spotify"]["top_new_artists"]} == {"Kite Theory", "Mira Sol"}
    assert s["moments"]["busiest_day"]["date"] == "2026-07-04"
    assert s["apple_health"]["step_sources"] == ["Alex's Apple Watch", "Alex's iPhone"]
    assert s["moments"]["workout_soundtrack"]["workouts_with_music"] >= 100
    assert "compared_with_previous_year" not in s  # 2025 history starts in July
    assert "top_searches" not in s["google_search"]
    assert not any("Hidden Artist" == a["name"] for a in s["spotify"]["top_artists"])
    scan = api.scan_exports(samples, "America/New_York")
    assert scan["netflix_profiles"] == ["Alex", "Kids"]
    assert set(scan["years"]) == {"2025", "2026"}
    notes = " ".join(f.get("note", "") or "" for f in scan["files"])
    assert "1 private-session streams left out" in notes and "ads left out" in notes and "trailers" in notes


def test_report_is_self_contained_bilingual_and_private(samples, tmp_path):
    out = tmp_path / "r.html"
    res = api.build_report(samples, str(out), 2026, "America/New_York", "zh", "share", False, None)
    html = out.read_text(encoding="utf-8")
    assert res["report"] == str(out.resolve()) and res["privacy"] == "share"
    assert 'data-lang="zh"' in html and "Your" in html and "你的" in html
    # Nothing is loaded from anywhere: no external src/href, and a strict content policy.
    assert not re.search(r'(src|href)="(https?:)?//', html)
    assert "default-src 'none'" in html
    assert "location.hash==='#zh'" in html  # page.html#zh opens in Chinese
    # Share mode: no device names, profile names, file names or search terms.
    for secret in ("Alex's iPhone", "Alex's Apple Watch", "Kids", "ViewingActivity.csv", "5k training plan"):
        assert secret not in html, secret
    full = tmp_path / "full.html"
    api.build_report(samples, str(full), 2026, "America/New_York", "en", "full", True, None)
    text = full.read_text(encoding="utf-8")
    assert "ViewingActivity.csv" in text and "5k training plan" in text


def test_report_escapes_everything_from_the_data(tmp_path):
    nasty = '<script>alert(1)</script>'
    rec = [{"ts": f"2026-02-0{d}T10:00:00Z", "ms_played": 200000, "master_metadata_track_name": nasty,
            "master_metadata_album_artist_name": '"><img src=x onerror=alert(2)>'} for d in range(1, 8)]
    (tmp_path / "Streaming_History_Audio_2026.json").write_text(json.dumps(rec))
    out = tmp_path / "r.html"
    api.build_report([str(tmp_path)], str(out), 2026, "UTC")
    html = out.read_text(encoding="utf-8")
    assert "<script>alert" not in html and "<img src=x" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert html.count("<script>") == 1  # only the page's own script


def test_report_will_not_overwrite_other_files(samples, tmp_path):
    other = tmp_path / "notes.html"
    other.write_text("<html>my own notes</html>")
    with pytest.raises(InputError, match="was not made by this tool"):
        api.build_report(samples, str(other), 2026, "UTC")
    with pytest.raises(InputError, match="must end in .html"):
        api.build_report(samples, str(tmp_path / "r.txt"), 2026, "UTC")
    mine = tmp_path / "mine.html"
    api.build_report(samples, str(mine), 2026, "UTC")
    api.build_report(samples, str(mine), 2025, "UTC")  # replacing its own report is fine
    assert "2025" in mine.read_text(encoding="utf-8")


def test_share_card_fits_and_has_both_languages(samples):
    s = api.year_in_review(samples, 2026, "America/New_York")
    for lang in ("en", "zh"):
        svg = report.share_card(s, lang)
        assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"') and 'viewBox="0 0 1080 1350"' in svg
        ys = [int(y) for y in re.findall(r' y="(\d+)"', svg)]
        assert max(ys) <= 1350 - 40
    assert "我的 2026" in report.share_card(s, "zh") and "MY 2026" in report.share_card(s, "en")


def test_export_guide():
    g = api.export_guide("youtube", "zh")
    assert list(g) == ["google"] and "takeout.google.com" in g["google"][0]
    assert set(api.export_guide()) == {"spotify", "google", "netflix", "apple_health"}
    with pytest.raises(InputError):
        api.export_guide("myspace")


def test_cache_notices_changed_files(tmp_path):
    f = tmp_path / "Streaming_History_Audio_2026.json"
    f.write_text(json.dumps(EXT))
    assert api.year_in_review([str(tmp_path)], 2026, "UTC")["spotify"]["plays"] == 1
    f.write_text(json.dumps(EXT + [dict(EXT[0], ts="2026-02-02T10:00:00Z")]))
    import os
    os.utime(f, ns=(1, 1))  # make sure the change is visible even on coarse clocks
    assert api.year_in_review([str(tmp_path)], 2026, "UTC")["spotify"]["plays"] == 2


def test_samples_are_deterministic(tmp_path):
    a = write_samples(tmp_path / "a")[0]
    b = write_samples(tmp_path / "b")[0]
    for rel in ("Spotify Extended Streaming History/Streaming_History_Audio_2026_1.json", "netflix/ViewingActivity.csv"):
        assert (Path(a) / rel).read_bytes() == (Path(b) / rel).read_bytes()
