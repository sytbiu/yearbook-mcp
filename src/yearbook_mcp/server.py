"""The MCP server. Every tool reads local files only; nothing is sent anywhere by this server."""

from __future__ import annotations

from typing import Any, Literal, Optional, Union

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__, api
from .analysis import TOP_KINDS
from .errors import InputError

INSTRUCTIONS = """\
A year in review built from the user's own data exports, entirely on this computer: Spotify
streaming history, Google Takeout (YouTube, YouTube Music, Google Search), Netflix viewing
history and Apple Health. Ask the user where their export files are (a folder, zip files or
single files; Takeout zips can be given as they are). If they have none yet, export_guide says
how to request each one. Start with scan_exports to see what was found, then year_in_review for
the whole picture, top_items / activity_over_time / what_happened_on for follow-up questions,
and build_report for a shareable HTML page in English and Chinese.
Pass the user's timezone (an IANA name such as 'America/New_York' or 'Asia/Shanghai') when you
know it, since hours and dates depend on it. Search terms are personal: they are left out unless
the user asks for them. Report numbers as the tools give them and mention any warnings, such as
a history that only covers part of the year.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITES_FILE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

PathsArg = Union[str, list[str]]
ListName = Literal[
    "artists", "tracks", "albums", "podcasts", "audiobooks", "channels", "videos", "youtube_searches",
    "music_artists", "music_songs", "shows", "titles", "searches", "workouts",
]
assert set(ListName.__args__) == set(TOP_KINDS)  # type: ignore[attr-defined]
Platform = Literal["spotify", "youtube", "youtube_music", "netflix", "google_search", "apple_health"]

PATHS_DOC = "Folders, zip files or single export files, as one path or a list of paths."
TZ_DOC = ("The user's timezone as an IANA name ('America/New_York') or offset ('+08:00'). "
          "Defaults to this computer's timezone.")


def _run(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except InputError as e:
        raise ToolError(str(e)) from e


server = MCPServer(name="yearbook", version=__version__, instructions=INSTRUCTIONS)


@server.tool(
    name="scan_exports",
    title="Find and check data exports",
    annotations=READ_ONLY,
    description=(
        "Look through folders and zip files for supported data exports and report what was found: each "
        "file's app, entries and date range, files that were skipped and why, which years have data, and "
        "Netflix profile names. Files are recognised by their content, so translated Takeout folder names "
        "work. " + PATHS_DOC
    ),
)
def scan_exports(paths: PathsArg, timezone: Optional[str] = None) -> dict[str, Any]:
    return _run(api.scan_exports, paths, timezone)


@server.tool(
    name="year_in_review",
    title="Summarise a year across all apps",
    annotations=READ_ONLY,
    description=(
        "The year in review: totals and top lists per app (Spotify minutes, plays, top artists, songs and "
        "podcasts; YouTube videos and channels; YouTube Music; Netflix hours and shows; Google searches; "
        "steps and workouts), month by month highlights, activity by hour and weekday, and moments across "
        "apps (busiest day, streaks, biggest binge, songs on repeat, workout soundtrack, new artists, "
        "night-owl share) plus a comparison with the same dates of the previous year when the history "
        "covers both. year defaults to the latest year with data. Search terms are only included when "
        "include_search_terms is true. " + PATHS_DOC
    ),
)
def year_in_review(paths: PathsArg, year: Optional[int] = None, timezone: Optional[str] = None,
                   netflix_profile: Optional[str] = None, top_n: int = 5,
                   include_search_terms: bool = False) -> dict[str, Any]:
    return _run(api.year_in_review, paths, year, timezone, netflix_profile, top_n, include_search_terms)


@server.tool(
    name="top_items",
    title="Rank artists, songs, channels, shows, searches or workouts",
    annotations=READ_ONLY,
    description=(
        "A ranked list for follow-up questions, with optional filters: month (1-12), hours (hour_from to "
        "hour_to on the user's clock; 22 to 3 wraps past midnight), weekday (0 = Monday), a text filter, "
        "or a custom date range (start_date and end_date, YYYY-MM-DD) instead of a year. Lists: artists, "
        "tracks, albums, podcasts, audiobooks (Spotify, ranked by minutes; tracks by plays of 30 s or "
        "more), channels, videos, youtube_searches (YouTube), music_artists, music_songs (YouTube Music), "
        "shows, titles (Netflix), searches (Google), workouts (Apple Health). Example: the artists the "
        "user played after midnight in March. " + PATHS_DOC
    ),
)
def top_items(paths: PathsArg, list_name: ListName, year: Optional[int] = None, start_date: Optional[str] = None,
              end_date: Optional[str] = None, timezone: Optional[str] = None, netflix_profile: Optional[str] = None,
              month: Optional[int] = None, hour_from: Optional[int] = None, hour_to: Optional[int] = None,
              weekday: Optional[int] = None, contains: Optional[str] = None, limit: int = 10) -> dict[str, Any]:
    return _run(api.top_items, paths, list_name, year, start_date, end_date, timezone, netflix_profile, month,
                hour_from, hour_to, weekday, contains, limit)


@server.tool(
    name="activity_over_time",
    title="Activity of one app over time",
    annotations=READ_ONLY,
    description=(
        "How much the user used one app per day, week, month, weekday or hour: Spotify in minutes, "
        "YouTube in videos, YouTube Music in songs, Netflix in minutes (or views when the history has no "
        "lengths), Google in searches, Apple Health in steps. " + PATHS_DOC
    ),
)
def activity_over_time(paths: PathsArg, platform: Platform, by: Literal["day", "week", "month", "weekday", "hour"] = "month",
                       year: Optional[int] = None, start_date: Optional[str] = None, end_date: Optional[str] = None,
                       timezone: Optional[str] = None, netflix_profile: Optional[str] = None) -> dict[str, Any]:
    return _run(api.activity_over_time, paths, platform, by, year, start_date, end_date, timezone, netflix_profile)


@server.tool(
    name="what_happened_on",
    title="Everything on one day",
    annotations=READ_ONLY,
    description=(
        "Everything recorded on one date (YYYY-MM-DD), in time order across apps: songs, videos, "
        "episodes, searches and workouts, plus that day's steps. " + PATHS_DOC
    ),
)
def what_happened_on(paths: PathsArg, date: str, timezone: Optional[str] = None, limit: int = 300) -> dict[str, Any]:
    return _run(api.what_happened_on, paths, date, timezone, limit)


@server.tool(
    name="build_report",
    title="Write a shareable year-in-review page",
    annotations=WRITES_FILE,
    description=(
        "Write a single self-contained HTML page (no internet needed) with the year in review: headline "
        "numbers, a week-by-week strip per app, month cards, hours of the day, top lists, moments, a "
        "comparison with last year, and a 1080x1350 share card that the page saves as a PNG. The page "
        "holds English and Chinese and switches with a button; lang picks the one shown first. "
        "privacy='share' (default) leaves out device names, Netflix profile names and file names so the "
        "page is safe to post; 'full' adds them. Search terms are only shown when include_search_terms "
        "is true. output_path defaults to ~/yearbook-<year>.html; an existing file is only replaced when "
        "this tool made it. " + PATHS_DOC
    ),
)
def build_report(paths: PathsArg, output_path: Optional[str] = None, year: Optional[int] = None,
                 timezone: Optional[str] = None, lang: Literal["en", "zh"] = "en",
                 privacy: Literal["share", "full"] = "share", include_search_terms: bool = False,
                 netflix_profile: Optional[str] = None) -> dict[str, Any]:
    return _run(api.build_report, paths, output_path, year, timezone, lang, privacy, include_search_terms,
                netflix_profile)


@server.tool(
    name="export_guide",
    title="How to download your data",
    annotations=READ_ONLY,
    description=(
        "Step-by-step instructions for requesting each export (Spotify, Google Takeout for YouTube and "
        "Search, Netflix, Apple Health), in English or Chinese, including how long each service says it "
        "takes."
    ),
)
def export_guide(platform: Optional[Literal["spotify", "google", "netflix", "apple_health"]] = None,
                 lang: Literal["en", "zh"] = "en") -> dict[str, Any]:
    return _run(api.export_guide, platform, lang)


def main() -> None:
    server.run()
