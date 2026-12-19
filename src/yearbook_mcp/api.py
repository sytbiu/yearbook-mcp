"""The operations behind the MCP tools and the command line. Everything runs locally."""

from __future__ import annotations

import os
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional, Union

from . import analysis, report
from .errors import InputError
from .files import fingerprint
from .model import PLATFORM_NAMES, PLATFORMS, Dataset
from .sources import load
from .timeutil import parse_date_arg, resolve_timezone

Paths = Union[str, list[str]]

_CACHE: "OrderedDict[tuple, Dataset]" = OrderedDict()
_CACHE_SIZE = 4
GENERATOR = "yearbook-mcp"


def _paths(paths: Paths) -> list[str]:
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, list) or not all(isinstance(p, str) and p.strip() for p in paths):
        raise InputError("paths must be a folder, zip or file path, or a list of them.")
    return [p.strip() for p in paths]


def dataset(paths: Paths) -> Dataset:
    plist = _paths(paths)
    key = (tuple(plist), fingerprint(plist))
    if key in _CACHE:
        _CACHE.move_to_end(key)
        return _CACHE[key]
    ds = load(plist)
    _CACHE[key] = ds
    while len(_CACHE) > _CACHE_SIZE:
        _CACHE.popitem(last=False)
    return ds


def _view(paths: Paths, year: Optional[int], timezone: Optional[str], start_date: Optional[str] = None,
          end_date: Optional[str] = None, netflix_profile: Optional[str] = None):
    ds = dataset(paths)
    tz, label, warning = resolve_timezone(timezone)
    start, end = parse_date_arg(start_date, "start_date"), parse_date_arg(end_date, "end_date")
    if year is not None and (start or end):
        raise InputError("Give either year or start_date/end_date, not both.")
    if year is not None and not (1970 <= int(year) <= 2100):
        raise InputError("year looks wrong.")
    view = analysis.make_view(ds, tz, label, int(year) if year is not None else None, start, end,
                              netflix_profile.strip() if netflix_profile else None)
    if warning:
        view.warnings.insert(0, warning)
    return view


def scan_exports(paths: Paths, timezone: Optional[str] = None) -> dict[str, Any]:
    ds = dataset(paths)
    tz, label, warning = resolve_timezone(timezone)
    years = analysis.years_available(ds, tz)
    files = []
    for f in ds.files:
        row: dict[str, Any] = {"file": f.name, "status": f.status}
        if f.fmt:
            row["format"] = f.fmt
        if f.platform:
            row["platform"] = " + ".join(PLATFORM_NAMES.get(p, p) for p in f.platform.split("+"))
        if f.events:
            row["entries"] = f.events
        if f.first:
            row["from"], row["to"] = f.first, f.last
        if f.note:
            row["note"] = f.note
        files.append(row)
    per_platform = {}
    for p in PLATFORMS:
        evs = [e for e in ds.events if e.platform == p]
        days = [analysis.item_for(e, tz).day for e in evs]
        if p == "apple_health" and ds.steps:
            days += list(analysis.daily_steps(ds, tz))
        if days:
            per_platform[PLATFORM_NAMES[p]] = {"from": min(days).isoformat(), "to": max(days).isoformat(),
                                               "entries": len(evs)}
    out: dict[str, Any] = {
        "timezone": label,
        "platforms": per_platform,
        "years": {str(y): {PLATFORM_NAMES[p]: n for p, n in c.items()} for y, c in years.items()},
        "files": files,
    }
    netflix_profiles = sorted({e.profile for e in ds.events if e.profile})
    if netflix_profiles:
        out["netflix_profiles"] = netflix_profiles
    warnings = ([warning] if warning else []) + ds.warnings
    if warnings:
        out["warnings"] = warnings
    return out


def year_in_review(paths: Paths, year: Optional[int] = None, timezone: Optional[str] = None,
                   netflix_profile: Optional[str] = None, top_n: int = 5,
                   include_search_terms: bool = False) -> dict[str, Any]:
    view = _view(paths, year, timezone, netflix_profile=netflix_profile)
    return analysis.summarize(view, top_n=top_n, include_search_terms=include_search_terms)


def top_items(paths: Paths, list_name: str, year: Optional[int] = None, start_date: Optional[str] = None,
              end_date: Optional[str] = None, timezone: Optional[str] = None,
              netflix_profile: Optional[str] = None, month: Optional[int] = None,
              hour_from: Optional[int] = None, hour_to: Optional[int] = None, weekday: Optional[int] = None,
              contains: Optional[str] = None, limit: int = 10) -> dict[str, Any]:
    view = _view(paths, year, timezone, start_date, end_date, netflix_profile)
    out = analysis.top_items(view, list_name, limit, month=month, hour_from=hour_from, hour_to=hour_to,
                             weekday=weekday, contains=contains)
    if view.warnings:
        out["warnings"] = view.warnings
    return out


def activity_over_time(paths: Paths, platform: str, by: str = "month", year: Optional[int] = None,
                       start_date: Optional[str] = None, end_date: Optional[str] = None,
                       timezone: Optional[str] = None, netflix_profile: Optional[str] = None) -> dict[str, Any]:
    view = _view(paths, year, timezone, start_date, end_date, netflix_profile)
    return analysis.series(view, platform, by)


def what_happened_on(paths: Paths, date: str, timezone: Optional[str] = None, limit: int = 300) -> dict[str, Any]:
    day = parse_date_arg(date, "date")
    if day is None:
        raise InputError("date is required, e.g. 2026-07-04.")
    if not 1 <= limit <= 2000:
        raise InputError("limit must be between 1 and 2000.")
    tz, label, _ = resolve_timezone(timezone)
    return analysis.day_detail(dataset(paths), tz, label, day, limit)


def build_report(paths: Paths, output_path: Optional[str] = None, year: Optional[int] = None,
                 timezone: Optional[str] = None, lang: str = "en", privacy: str = "share",
                 include_search_terms: bool = False, netflix_profile: Optional[str] = None) -> dict[str, Any]:
    if lang not in ("en", "zh"):
        raise InputError("lang must be 'en' or 'zh'. The page can switch languages either way.")
    if privacy not in report.PRIVACY_MODES:
        raise InputError("privacy must be 'share' (safe to post) or 'full' (adds file names and devices).")
    view = _view(paths, year, timezone, netflix_profile=netflix_profile)
    summary = analysis.summarize(view, top_n=5, include_search_terms=include_search_terms)
    html = report.render(view, lang, privacy, include_search_terms, summary)
    if output_path:
        out = Path(os.path.expanduser(output_path))
    else:
        out = Path.home() / f"yearbook-{view.label}.html"
    if out.suffix.lower() not in (".html", ".htm"):
        raise InputError("output_path must end in .html.")
    out = out.resolve()
    if out.exists():
        head = out.read_bytes()[:4096]
        if f'name="generator" content="{GENERATOR}"'.encode() not in head:
            raise InputError(f"{out} already exists and was not made by this tool; choose another output_path.")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    result: dict[str, Any] = {
        "report": str(out),
        "bytes": len(html.encode("utf-8")),
        "period": summary["period"],
        "timezone": summary["timezone"],
        "platforms": summary["platforms"],
        "privacy": privacy,
        "search_terms_included": include_search_terms,
        "how_to_view": "Open the file in any browser. It needs no internet connection. Use the button at the top "
                       "to switch between English and Chinese, and 'Download share card' for a PNG.",
    }
    if summary.get("warnings"):
        result["warnings"] = summary["warnings"]
    return result


GUIDE = {
    "spotify": {
        "en": [
            "Open spotify.com/account/privacy in a browser and sign in.",
            "Under 'Download your data', tick 'Extended streaming history' (your whole history; Spotify says it "
            "can take up to 30 days). 'Account data' is faster (Spotify says up to 5 days) but covers only the last year.",
            "Confirm the request from the email Spotify sends, then download the zip when it arrives.",
            "Give this tool the zip or the unzipped folder; nothing needs renaming.",
        ],
        "zh": [
            "在浏览器打开 spotify.com/account/privacy 并登录。",
            "在“下载你的数据”中勾选“Extended streaming history”（完整历史，Spotify 说最长可能要 30 天）。"
            "“Account data”更快（Spotify 说最长 5 天），但只含最近一年。",
            "在 Spotify 发来的邮件里确认申请，收到下载邮件后下载 zip。",
            "把 zip 或解压后的文件夹交给本工具即可，不用改名。",
        ],
    },
    "google": {
        "en": [
            "Open takeout.google.com and click 'Deselect all'.",
            "Tick 'YouTube and YouTube Music'. Under 'Multiple formats', set history to JSON (HTML also works). "
            "Under 'All YouTube data included', keeping only 'history' makes the export much smaller.",
            "For Google searches, also tick 'My Activity' and set its format to JSON.",
            "Choose 'Export once' and a .zip file, then download the zip(s) from the email. Do not unzip if you "
            "prefer: the tool reads zips directly, even when Takeout splits them into several parts.",
        ],
        "zh": [
            "打开 takeout.google.com，点“取消全选”。",
            "勾选“YouTube 和 YouTube Music”。在“多种格式”里把历史记录设为 JSON（HTML 也能用）。"
            "在“包含所有 YouTube 数据”里只保留“历史记录”，导出会小很多。",
            "如果要统计 Google 搜索，再勾选“我的活动”，格式选 JSON。",
            "选择“导出一次”和 .zip 格式，收到邮件后下载。不用解压：本工具可以直接读取 zip，"
            "分成多个包也没关系。",
        ],
    },
    "netflix": {
        "en": [
            "Quick version: on netflix.com go to Account, pick a profile, open 'Viewing activity' and click "
            "'Download all'. This gives NetflixViewingHistory.csv with dates only.",
            "Full version (with times and lengths): open netflix.com/account/getmyinfo and submit the request. "
            "Netflix emails a download link; it can take up to 30 days. Use CONTENT_INTERACTION/ViewingActivity.csv "
            "from it (or just the whole zip).",
            "If several people share the account, tell the tool your profile name.",
        ],
        "zh": [
            "快速版：在 netflix.com 进入“账户”，选择你的个人资料，打开“观看记录”，点击“全部下载”。"
            "会得到只含日期的 NetflixViewingHistory.csv。",
            "完整版（含时间和时长）：打开 netflix.com/account/getmyinfo 提交申请。Netflix 会发邮件给你下载链接，"
            "最长可能要 30 天。使用其中的 CONTENT_INTERACTION/ViewingActivity.csv（或直接给整个 zip）。",
            "如果账号有几个人共用，告诉本工具你的个人资料名称。",
        ],
    },
    "apple_health": {
        "en": [
            "On your iPhone, open the Health app and tap your picture or initials at the top right.",
            "Tap 'Export All Health Data' and confirm. It can take a few minutes.",
            "Save export.zip to Files, AirDrop it to your Mac, or send it to your computer another way.",
            "Give this tool export.zip. Only step counts and workouts are read.",
        ],
        "zh": [
            "在 iPhone 上打开“健康”App，点右上角的头像。",
            "点“导出所有健康数据”并确认，可能需要几分钟。",
            "把 export.zip 存到“文件”、隔空投送到 Mac，或用其他方式传到电脑。",
            "把 export.zip 交给本工具。只会读取步数和锻炼记录。",
        ],
    },
}


def export_guide(platform: Optional[str] = None, lang: str = "en") -> dict[str, Any]:
    if lang not in ("en", "zh"):
        raise InputError("lang must be 'en' or 'zh'.")
    keys = list(GUIDE)
    if platform:
        p = platform.strip().lower().replace(" ", "_")
        aliases = {"youtube": "google", "youtube_music": "google", "google_search": "google", "takeout": "google",
                   "health": "apple_health", "apple": "apple_health"}
        p = aliases.get(p, p)
        if p not in GUIDE:
            raise InputError(f"No guide for {platform!r}. Choose one of: spotify, google, netflix, apple_health.")
        keys = [p]
    return {k: GUIDE[k][lang] for k in keys}
