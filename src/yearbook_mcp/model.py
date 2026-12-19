"""Plain data types shared by the parsers, the analysis and the report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

# Platforms, in the order they are shown everywhere.
PLATFORMS = ("spotify", "youtube", "youtube_music", "netflix", "google_search", "apple_health")

PLATFORM_NAMES = {
    "spotify": "Spotify",
    "youtube": "YouTube",
    "youtube_music": "YouTube Music",
    "netflix": "Netflix",
    "google_search": "Google Search",
    "apple_health": "Apple Health",
}

# Event kinds per platform:
#   spotify:        track, podcast, audiobook
#   youtube:        video, search
#   youtube_music:  song
#   netflix:        view
#   google_search:  search
#   apple_health:   workout
# Step counts are not events; they live in Dataset.steps.


@dataclass(frozen=True, slots=True)
class Event:
    platform: str
    kind: str
    # When it started. Timezone-aware (UTC) for almost every source. A naive datetime means
    # "wall-clock time in the user's own timezone" (some Takeout HTML exports only give that).
    start: datetime
    seconds: Optional[float] = None  # how long, when the export says so
    title: Optional[str] = None  # track, video, episode, search query, workout type
    creator: Optional[str] = None  # artist, channel, podcast show, Netflix show
    group: Optional[str] = None  # album; Netflix season
    # Set when the export only gives a calendar date (Netflix's simple history). The date is
    # already the user's local date, so it is never shifted by a timezone.
    local_date: Optional[date] = None
    skipped: bool = False  # Spotify: the user skipped it
    distance_km: Optional[float] = None  # workouts
    energy_kcal: Optional[float] = None  # workouts
    profile: Optional[str] = None  # Netflix profile name
    source_file: str = ""

    @property
    def precise(self) -> bool:
        """True when the time of day is known."""
        return self.local_date is None


@dataclass(slots=True)
class FileResult:
    """What happened to one input file."""

    name: str
    platform: Optional[str] = None
    fmt: Optional[str] = None  # e.g. "spotify-extended", "takeout-json"
    events: int = 0
    first: Optional[str] = None
    last: Optional[str] = None
    status: str = "used"  # used | ignored | skipped | error
    note: Optional[str] = None


@dataclass(slots=True)
class Dataset:
    events: list[Event] = field(default_factory=list)
    # Apple Health steps: (source name, UTC 15-minute slot start as epoch seconds) -> steps.
    # Kept per source so that iPhone and Watch are not counted twice (see analysis).
    steps: dict[tuple[str, int], float] = field(default_factory=dict)
    files: list[FileResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def platforms(self) -> list[str]:
        present = {e.platform for e in self.events}
        if self.steps:
            present.add("apple_health")
        return [p for p in PLATFORMS if p in present]
