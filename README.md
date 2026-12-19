# yearbook-mcp

**English** · [简体中文](README.zh-CN.md)

Your year in review, from the data exports you can download yourself: Spotify, YouTube and
YouTube Music, Google Search, Netflix and Apple Health, combined into one story and made
entirely on your computer. Use it from an AI assistant as an MCP server ("what did I listen
to after midnight in March?"), or from the command line, and get a page you can share in
English or Chinese.

**[Open the live demo](https://sytbiu.github.io/yearbook-mcp/)**, a full report made from invented sample data.

![The top of a report, made from the invented sample data](docs/report-en.png)

## Why another "Wrapped"?

Most year-in-review tools read one app. Your year happened across all of them, and the
interesting parts are in between: the week you stopped running and started a series, the
music you actually play during workouts, the night you searched for train tickets and then
watched three travel videos. yearbook-mcp reads each export properly, puts everything on
your own clock, and lets you (or your assistant) ask questions across apps.

- **Local only.** Files are read from disk, zips are read in place, and the report page
  loads nothing from the internet (it carries a strict content security policy).
- **Built for real exports.** Files are recognised by what is inside them, not by their
  names, so Takeout folders in any language work. Duplicates (the same history in JSON
  and HTML, the extended and the short Spotify history, two Apple Health exports) are
  noticed and counted once.
- **Honest numbers.** Partial histories are flagged, and last year is only compared over
  the same dates and only for apps whose history covers both. See
  [how things are counted](#how-things-are-counted).
- **Bilingual.** One page holds English and Chinese with a switch at the top; the share
  card comes in both languages.

## What you get

- Headline numbers per app, and a week-by-week strip that lines all apps up on one year.
- Month-by-month cards: your top artist, channel and show of each month, and daily steps.
- Your day: when each app has you, hour by hour.
- Top lists: artists, songs, podcasts, channels, videos you rewatched, shows, workouts.
- Moments across apps: busiest day, longest streak, biggest binge, a song on repeat, your
  workout soundtrack (Spotify plays during Apple Health workouts), artists that were new
  to you, night-owl share, first song of the year.
- A comparison with the previous year when your history reaches back that far.
- A 1080 × 1350 share card the page saves as a PNG.

![Share cards in English and Chinese](docs/share-cards.png)

## Supported exports

| App | File | How to get it |
| --- | --- | --- |
| Spotify | `Streaming_History_Audio_*.json` (extended, whole history) or `StreamingHistory_music_*.json` / `StreamingHistory_podcast_*.json` (account data, last year) | spotify.com/account/privacy → Download your data. Spotify says the extended history can take up to 30 days. |
| YouTube, YouTube Music | Takeout `watch-history.json` / `search-history.json`, or the `.html` versions | takeout.google.com → YouTube and YouTube Music (history; JSON preferred) |
| Google Search | Takeout `My Activity/Search/MyActivity.json` (or `.html`) | takeout.google.com → My Activity |
| Netflix | `NetflixViewingHistory.csv` (dates only) or `ViewingActivity.csv` from the full data download (times and lengths) | Account → Viewing activity → Download all; or netflix.com/account/getmyinfo |
| Apple Health | `export.zip` / `export.xml` (steps and workouts are read) | Health app → your picture → Export All Health Data |

`yearbook guide` (or the `export_guide` tool) prints these steps in English or Chinese.

## Use it with an AI assistant (MCP)

The package is not on PyPI yet; install it from GitHub with [uv](https://docs.astral.sh/uv/).

**Claude Code**

```bash
claude mcp add yearbook -- uvx --from git+https://github.com/sytbiu/yearbook-mcp yearbook-mcp
```

**Claude Desktop** and other MCP clients (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "yearbook": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/sytbiu/yearbook-mcp", "yearbook-mcp"]
    }
  }
}
```

Then ask, for example: *"My exports are in ~/Downloads/exports. What did my 2026 look like?
I'm in Asia/Shanghai."* The skill in [`skill/yearbook/SKILL.md`](skill/yearbook/SKILL.md)
describes a good conversation flow for assistants that support skills.

| Tool | What it does |
| --- | --- |
| `scan_exports` | Finds export files in folders and zips, shows what each one holds, which years have data and which files were skipped and why. |
| `year_in_review` | The whole summary as structured data. |
| `top_items` | Ranked artists, tracks, albums, podcasts, channels, videos, shows, searches or workouts, filtered by month, hours (22 to 3 wraps past midnight), weekday, text or dates. |
| `activity_over_time` | One app by day, week, month, weekday or hour. |
| `what_happened_on` | Everything on one date, across apps, in time order. |
| `build_report` | Writes the HTML page. |
| `export_guide` | How to request each export. |

## Use it from the command line

```bash
# Try it with invented sample data:
uvx --from git+https://github.com/sytbiu/yearbook-mcp yearbook demo --open

# Your own exports (folders, zips or files, as many as you like):
yearbook scan ~/Downloads/exports
yearbook report ~/Downloads/exports --tz Asia/Shanghai --lang zh --open
yearbook summary ~/Downloads/exports --year 2026 --tz America/New_York
```

## Privacy

Nothing is uploaded by this tool. If you use it through an AI assistant, the numbers and
titles the tools return are sent to that assistant like anything else you share with it.

The report has two modes. `share` (the default) leaves out device names (such as "Alex's
iPhone"), Netflix profile names and file names, so the page is safe to post. `full` adds
them. Search terms are personal, so they appear only when you ask for them
(`include_search_terms` / `--search-terms`). Spotify private-session streams and YouTube
ads are left out of everything.

## How things are counted

- Days and hours are on your clock, in the timezone you pass (or your computer's).
  A stream or video belongs to the moment it started.
- A **Spotify play** is a stream of at least 30 seconds; shorter streams still add their
  minutes. Artists are ranked by minutes, songs by plays.
- **YouTube** exports have no watch time, so YouTube is counted in videos. Removed or private
  videos count as watched but have no title. **YouTube Music** counts songs played.
- A **Netflix view** is a row of at least one minute (trailers and previews are left out).
  Hours come from the full data download; the simple CSV only has dates. Show names are
  split from titles like `Show: Season 2: Episode`. If several people share the account,
  pass `netflix_profile`.
- **Steps**: iPhone and Apple Watch both record the same walk, so a day's total is the larger
  of the per-device totals rather than their sum. On days you switch devices this can be a
  little below the Health app's own figure.
- **New to you** artists are only reported when your Spotify history reaches back at least
  six months before the year.
- **Compared with last year** uses the same dates in both years (January 1 up to the last
  day with data this year), and skips apps whose history does not cover those dates in both.

### Known limits

- Takeout HTML dates are read in English and Chinese formats; for other languages, export
  JSON instead (the scan tells you how many entries could not be read). In HTML exports an
  ambiguous zone abbreviation such as CST is read as your own local time.
- The simple Netflix CSV writes dates in the account's locale. The tool works out the day
  and month order from the file's newest-first order, and warns when it cannot tell.
- Apple Health: only steps and workouts are read. Sleep, heart rate and the rest are ignored.

## Development

```bash
uv sync
uv run pytest
uv run yearbook demo --open
# Rebuild the live demo page:
uv run yearbook demo -o docs/index.html
```

The tests run against hand-written fixtures for each format and against
`yearbook_mcp/samples.py`, which writes a full set of realistic, entirely invented exports
(the same data as the screenshots).

## About this project

Built by [sytbiu](https://github.com/sytbiu) with help from an AI coding assistant (Claude).
Every part was reviewed and tested before release; the notes at the top of each parser
describe the export format it reads.

## License

MIT. Spotify, YouTube, Google, Netflix and Apple Health are trademarks of their owners;
this project is not affiliated with or endorsed by any of them.
