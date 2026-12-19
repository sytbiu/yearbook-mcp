"""Spotify data downloads.

Two formats exist (support.spotify.com, "Understanding your data"):

* Extended streaming history (``Streaming_History_Audio_*.json``, older ``endsong_*.json``):
  one object per stream with ``ts`` (end of stream, UTC), ``ms_played``,
  ``master_metadata_track_name`` / ``master_metadata_album_artist_name`` /
  ``master_metadata_album_album_name`` for music, ``episode_name`` / ``episode_show_name`` for
  podcasts, ``audiobook_title`` / ``audiobook_chapter_title`` for audiobooks, plus
  ``reason_end``, ``skipped``, ``incognito_mode`` and more.
* Account data (``StreamingHistory_music_*.json``, ``StreamingHistory_podcast_*.json``, older
  ``StreamingHistory*.json``): ``endTime`` as ``YYYY-MM-DD HH:MM`` in UTC, ``msPlayed``, and
  ``artistName`` / ``trackName`` or ``podcastName`` / ``episodeName``. Covers the last year only.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..model import Event
from ..timeutil import parse_timestamp


class Counters:
    def __init__(self) -> None:
        self.private = 0
        self.unknown = 0
        self.bad = 0


def _str(v: Any) -> str | None:
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


def parse_extended(records: list, source: str, counters: Counters) -> list[Event]:
    out: list[Event] = []
    for r in records:
        if not isinstance(r, dict):
            counters.bad += 1
            continue
        try:
            end = parse_timestamp(str(r["ts"]))
            ms = float(r.get("ms_played") or 0)
        except (KeyError, ValueError, TypeError):
            counters.bad += 1
            continue
        if ms < 0:
            counters.bad += 1
            continue
        if r.get("incognito_mode") is True:
            # Private sessions are left out, as Spotify leaves them out of its own recap.
            counters.private += 1
            continue
        start = end - timedelta(milliseconds=ms)
        skipped = r.get("skipped") is True or r.get("reason_end") == "fwdbtn"
        track = _str(r.get("master_metadata_track_name"))
        episode = _str(r.get("episode_name"))
        book = _str(r.get("audiobook_title"))
        if track:
            out.append(Event("spotify", "track", start, ms / 1000, track,
                             _str(r.get("master_metadata_album_artist_name")),
                             _str(r.get("master_metadata_album_album_name")),
                             skipped=skipped, source_file=source))
        elif episode or _str(r.get("episode_show_name")):
            out.append(Event("spotify", "podcast", start, ms / 1000, episode,
                             _str(r.get("episode_show_name")), skipped=skipped, source_file=source))
        elif book:
            out.append(Event("spotify", "audiobook", start, ms / 1000,
                             _str(r.get("audiobook_chapter_title")), book, skipped=skipped,
                             source_file=source))
        else:
            counters.unknown += 1  # e.g. a track Spotify no longer has metadata for
    return out


def parse_account(records: list, source: str, counters: Counters) -> list[Event]:
    out: list[Event] = []
    for r in records:
        if not isinstance(r, dict):
            counters.bad += 1
            continue
        try:
            end = parse_timestamp(str(r["endTime"]))
            ms = float(r.get("msPlayed") or 0)
        except (KeyError, ValueError, TypeError):
            counters.bad += 1
            continue
        if ms < 0:
            counters.bad += 1
            continue
        start = end - timedelta(milliseconds=ms)
        if "podcastName" in r or "episodeName" in r:
            out.append(Event("spotify", "podcast", start, ms / 1000, _str(r.get("episodeName")),
                             _str(r.get("podcastName")), source_file=source))
        elif _str(r.get("trackName")):
            out.append(Event("spotify", "track", start, ms / 1000, _str(r.get("trackName")),
                             _str(r.get("artistName")), source_file=source))
        else:
            counters.unknown += 1
    return out


def sniff(head: bytes) -> str | None:
    """Recognise a Spotify streaming history file from its first bytes."""
    text = head.lstrip()[:1].decode("ascii", "ignore")
    if text != "[":
        return None
    if b'"ms_played"' in head and b'"ts"' in head:
        return "spotify-extended"
    if b'"msPlayed"' in head and b'"endTime"' in head:
        return "spotify-account"
    if head.strip() == b"[]":
        return None
    return None
