"""Google Takeout activity: YouTube / YouTube Music watch and search history, Google Search.

Takeout writes these as JSON (when you pick JSON) or HTML (the default). Folder names, file
names and the words inside ("Watched …", "Searched for …") are translated into the account's
language, so this module recognises entries by their links instead:

* ``…youtube.com/watch?v=…`` is a video watched, ``music.youtube.com/watch`` a song played;
* ``…youtube.com/results?search_query=…`` is a YouTube search;
* ``google.<tld>/search?q=…`` is a Google search.

The translated "Watched" prefix in front of video titles is learned from the file itself.

JSON entry (YouTube watch history)::

    {"header": "YouTube", "title": "Watched Some video",
     "titleUrl": "https://www.youtube.com/watch?v=abc",
     "subtitles": [{"name": "Channel", "url": "https://www.youtube.com/channel/UC…"}],
     "time": "2026-03-01T12:00:00.123Z", "products": ["YouTube"],
     "activityControls": ["YouTube watch history"]}

Ads carry ``"details": [{"name": "From Google Ads"}]`` and are left out.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import parse_qs, urlsplit

from ..model import Event
from ..timeutil import parse_timestamp

# Known "watched" / "searched" prefixes, used when a file is too small to learn its own.
KNOWN_PREFIXES = (
    "Watched ", "Searched for ", "Listened to ",
    "已观看 ", "观看了 ", "搜索了 ", "已搜索 ", "已觀看 ", "搜尋了 ", "觀看了 ",
    "Angesehen: ", "Gesucht nach: ", "A regardé ", "Recherche : ", "Vu ", "Visto ", "Has visto ",
    "Guardato ", "Hai guardato ", "Assistiu a ", "Pesquisou ", "Просмотрено: ", "Вы смотрели ",
    "視聴しました: ", "を視聴しました", "시청함: ", "Bekeken: ", "Obejrzano: ",
)


class Counters:
    def __init__(self) -> None:
        self.ads = 0
        self.other = 0
        self.bad = 0
        self.unparsed_dates = 0


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def classify_url(url: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """Return (kind, search query) for a Takeout link.

    kind is one of "video", "song", "yt_search", "search" or None.
    """
    if not url:
        return None, None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None, None
    host = (parts.hostname or "").lower()
    path = parts.path or ""
    if host == "music.youtube.com" and path.startswith("/watch"):
        return "song", None
    if host.endswith("youtube.com") or host == "youtu.be":
        if path.startswith("/watch") or path.startswith("/shorts/") or host == "youtu.be":
            return "video", None
        if path.startswith("/results"):
            q = parse_qs(parts.query).get("search_query") or parse_qs(parts.query).get("q")
            return "yt_search", (q[0].strip() if q else None)
        return None, None
    # google.com, google.co.uk, google.com.hk, …
    labels = host.split(".")
    if "google" in labels and path == "/search":
        q = parse_qs(parts.query).get("q")
        if q and q[0].strip():
            return "search", q[0].strip()
    return None, None


def learn_prefix(titles: list[str], creators: Optional[list[Optional[str]]] = None) -> str:
    """Find the translated verb ("Watched ") in front of every title in one file.

    Titles from different channels share nothing but that verb, so one title per channel is
    compared. With fewer than five channels the list of known prefixes is used instead.
    """
    pairs = [(t, (creators[i] if creators else None)) for i, t in enumerate(titles) if t]
    reps: dict[str, str] = {}
    for t, c in pairs:
        reps.setdefault(c if c is not None else f"\0{t}", t)
    samples = list(reps.values())
    if len(reps) >= 5 and sum(1 for k in reps if not k.startswith("\0")) >= 5:
        best = ""
        for n in range(1, 41):
            counts = Counter(t[:n] for t in samples if len(t) > n)
            if not counts:
                break
            prefix, freq = counts.most_common(1)[0]
            if freq >= 0.9 * len(samples):
                best = prefix
            else:
                break
        for known in KNOWN_PREFIXES:
            if best.startswith(known):
                return known
        if best and best[-1] not in " :：":
            cut = max(best.rfind(" "), best.rfind(":"), best.rfind("："))
            if cut >= 0:
                best = best[: cut + 1]
            elif best.isascii():
                best = ""  # a Latin-script verb always ends in a space or colon
        if best.strip():
            return best
    counts: Counter = Counter()
    for t, _ in pairs:
        for known in KNOWN_PREFIXES:
            if t.startswith(known):
                counts[known] += 1
                break
            if known.strip() != known and t.startswith(known.strip()) and not known[0].isascii():
                counts[known.strip()] += 1  # CJK exports may leave out the space
                break
    return counts.most_common(1)[0][0] if counts else ""


def _strip(title: Optional[str], prefix: str) -> Optional[str]:
    if not title:
        return None
    if prefix and title.startswith(prefix):
        title = title[len(prefix):]
    elif prefix and title.startswith(prefix.strip()):
        title = title[len(prefix.strip()):]
    return title.strip() or None


def _channel(subtitles: Any) -> Optional[str]:
    if isinstance(subtitles, list) and subtitles and isinstance(subtitles[0], dict):
        name = subtitles[0].get("name")
        if isinstance(name, str) and name.strip():
            name = name.strip()
            return re.sub(r"\s+-\s+Topic$", "", name)
    return None


def _is_ad(entry: dict) -> bool:
    details = entry.get("details")
    if not isinstance(details, list):
        return False
    for d in details:
        name = d.get("name", "") if isinstance(d, dict) else ""
        if "Google Ads" in name or "广告" in name or "廣告" in name:
            return True
    return False


def parse_activity_json(entries: list, source: str, counters: Counters) -> list[Event]:
    rows: list[tuple[dict, Optional[str], Optional[str]]] = []
    for e in entries:
        if not isinstance(e, dict) or "time" not in e:
            counters.bad += 1
            continue
        kind, query = classify_url(e.get("titleUrl"))
        rows.append((e, kind, query))
    # Entries without a link: removed or private videos. Treat them as watches when the file is
    # mostly watches (the watch-history file), otherwise ignore them.
    kinds = Counter(k for _, k, _ in rows if k)
    mostly_watches = bool(kinds) and (kinds["video"] + kinds["song"]) >= 0.5 * sum(kinds.values())
    watched = [e for e, k, _ in rows if k in ("video", "song")]
    prefix = learn_prefix([str(e.get("title", "")) for e in watched], [_channel(e.get("subtitles")) for e in watched])
    out: list[Event] = []
    for e, kind, query in rows:
        try:
            when = parse_timestamp(str(e["time"]))
        except ValueError:
            counters.bad += 1
            continue
        if kind is None and mostly_watches and not e.get("titleUrl") and _looks_youtube(e):
            kind = "video_removed"
        if kind is None:
            counters.other += 1
            continue
        if kind in ("video", "song", "video_removed") and _is_ad(e):
            counters.ads += 1
            continue
        header = str(e.get("header", ""))
        if kind == "song" or (kind == "video" and header == "YouTube Music"):
            out.append(Event("youtube_music", "song", when, None, _strip(e.get("title"), prefix),
                             _channel(e.get("subtitles")), source_file=source))
        elif kind == "video":
            out.append(Event("youtube", "video", when, None, _strip(e.get("title"), prefix),
                             _channel(e.get("subtitles")), source_file=source))
        elif kind == "video_removed":
            out.append(Event("youtube", "video", when, None, None, None, source_file=source))
        elif kind == "yt_search":
            if query:
                out.append(Event("youtube", "search", when, None, query, source_file=source))
            else:
                counters.other += 1
        elif kind == "search":
            out.append(Event("google_search", "search", when, None, query, source_file=source))
    return out


def _looks_youtube(e: dict) -> bool:
    products = e.get("products")
    header = str(e.get("header", ""))
    return "YouTube" in header or (isinstance(products, list) and any("YouTube" in str(p) for p in products))


def sniff_json(head: bytes) -> bool:
    return head.lstrip()[:1] == b"[" and b'"time"' in head and (b'"header"' in head or b'"products"' in head)


# ----------------------------------------------------------------------------------------- HTML

_OUTER = re.compile(r'<div class="outer-cell[^"]*">', re.IGNORECASE)
_CONTENT = re.compile(
    r'<div class="content-cell[^"]*mdl-typography--body-1"\s*>(.*?)</div>', re.IGNORECASE | re.DOTALL
)
_CAPTION = re.compile(r'<div class="content-cell[^"]*mdl-typography--caption"\s*>(.*?)</div>', re.IGNORECASE | re.DOTALL)
_HEADER = re.compile(r'<p class="mdl-typography--title"\s*>(.*?)<', re.IGNORECASE | re.DOTALL)
_LINK = re.compile(r'<a\s[^>]*href="([^"]*)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
# Timezone abbreviations that Takeout prints and that mean one thing only.
_ABBREV = {
    "UTC": 0, "GMT": 0, "WET": 0, "BST": 60, "IST": None, "CET": 60, "CEST": 120, "EET": 120,
    "EEST": 180, "MSK": 180, "EST": -300, "EDT": -240, "CST": None, "CDT": -300, "MST": -420,
    "MDT": -360, "PST": -480, "PDT": -420, "AKST": -540, "AKDT": -480, "HST": -600, "JST": 540,
    "KST": 540, "AEST": 600, "AEDT": 660, "ACST": 570, "ACDT": 630, "AWST": 480, "NZST": 720,
    "NZDT": 780, "HKT": 480, "SGT": 480,
}

_EN_DATE = [
    # Dec 1, 2026, 9:00:01 PM EST   (US English)
    re.compile(r"^(?P<mon>[A-Za-z]{3})[a-z]*\.? (?P<d>\d{1,2}), (?P<y>\d{4}),? (?P<H>\d{1,2}):(?P<M>\d{2})(?::(?P<S>\d{2}))?\s*(?P<ampm>[AaPp]\.?[Mm]\.?)?\s*(?P<tz>.*)$"),
    # 1 Dec 2026, 21:00:01 GMT   (UK English and similar)
    re.compile(r"^(?P<d>\d{1,2}) (?P<mon>[A-Za-z]{3})[a-z]*\.? (?P<y>\d{4}),? (?P<H>\d{1,2}):(?P<M>\d{2})(?::(?P<S>\d{2}))?\s*(?P<ampm>[AaPp]\.?[Mm]\.?)?\s*(?P<tz>.*)$"),
]
# 2026年12月1日 21:00:01 GMT+08:00  (Chinese, Japanese)
_CJK_DATE = re.compile(r"^(?P<y>\d{4})年(?P<mo>\d{1,2})月(?P<d>\d{1,2})日\s*(?P<ampm>上午|下午)?\s*(?P<H>\d{1,2}):(?P<M>\d{2})(?::(?P<S>\d{2}))?\s*(?P<tz>.*)$")
# 2026-12-01 21:00:01 or 2026/12/01 21:00:01
_NUM_DATE = re.compile(r"^(?P<y>\d{4})[-/.](?P<mo>\d{1,2})[-/.](?P<d>\d{1,2}),?\s+(?P<H>\d{1,2}):(?P<M>\d{2})(?::(?P<S>\d{2}))?\s*(?P<tz>.*)$")


def _tz_from_token(token: str) -> Optional[timezone] | str:
    token = token.strip()
    if not token:
        return "naive"
    m = re.fullmatch(r"(?:GMT|UTC)\s*([+-])(\d{1,2})(?::?(\d{2}))?", token, re.IGNORECASE)
    if m:
        sign = -1 if m.group(1) == "-" else 1
        return timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)))
    minutes = _ABBREV.get(token.upper(), "unknown")
    if minutes is None or minutes == "unknown":
        return "naive"  # ambiguous (CST, IST) or unknown: keep wall-clock time
    return timezone(timedelta(minutes=minutes))  # type: ignore[arg-type]


def parse_html_date(text: str) -> Optional[datetime]:
    """Parse a Takeout HTML date. Returns UTC-aware, or naive wall-clock time, or None."""
    text = text.replace("\u202f", " ").replace("\xa0", " ").strip()
    groups = None
    month = None
    for pat in _EN_DATE:
        m = pat.match(text)
        if m and m.group("mon")[:3].lower() in _MONTHS:
            groups = m.groupdict()
            month = _MONTHS[m.group("mon")[:3].lower()]
            break
    if groups is None:
        m = _CJK_DATE.match(text) or _NUM_DATE.match(text)
        if not m:
            return None
        groups = m.groupdict()
        month = int(groups["mo"])
    hour = int(groups["H"])
    ampm = (groups.get("ampm") or "").replace(".", "").lower()
    if ampm in ("pm", "下午") and hour < 12:
        hour += 12
    elif ampm in ("am", "上午") and hour == 12:
        hour = 0
    try:
        naive = datetime(int(groups["y"]), month, int(groups["d"]), hour, int(groups["M"]), int(groups["S"] or 0))
    except ValueError:
        return None
    tz = _tz_from_token(groups.get("tz") or "")
    if tz == "naive":
        return naive
    return naive.replace(tzinfo=tz).astimezone(timezone.utc)  # type: ignore[arg-type]


def _text(fragment: str) -> str:
    return html.unescape(_TAG.sub("", fragment)).replace("\xa0", " ").strip()


def parse_activity_html(doc: str, source: str, counters: Counters) -> list[Event]:
    cells = _OUTER.split(doc)[1:]
    parsed = []
    for cell in cells:
        content = _CONTENT.search(cell)
        if not content:
            counters.bad += 1
            continue
        body = content.group(1)
        caption = _CAPTION.search(cell)
        header_m = _HEADER.search(cell)
        header = _text(header_m.group(1)) if header_m else ""
        segments = [s for s in re.split(r"<br\s*/?>", body, flags=re.IGNORECASE)]
        segs_text = [_text(s) for s in segments]
        nonempty = [t for t in segs_text if t]
        if not nonempty:
            counters.bad += 1
            continue
        when = parse_html_date(nonempty[-1])
        links = _LINK.findall(body)
        first_url = html.unescape(links[0][0]) if links else None
        title_text = segs_text[0]  # "Watched Some video"
        anchor_title = _text(links[0][1]) if links else None
        channel = None
        if len(links) >= 2:
            channel = re.sub(r"\s+-\s+Topic$", "", _text(links[1][1])) or None
        is_ad = bool(caption and ("Google Ads" in caption.group(1) or "广告" in caption.group(1)))
        parsed.append((header, first_url, title_text, anchor_title, channel, when, is_ad))
    kinds = Counter(classify_url(p[1])[0] for p in parsed if p[1])
    mostly_watches = bool(kinds) and (kinds["video"] + kinds["song"]) >= 0.5 * sum(kinds.values())
    out: list[Event] = []
    for header, url, title_text, anchor, channel, when, is_ad in parsed:
        kind, query = classify_url(url)
        if when is None:
            counters.unparsed_dates += 1
            continue
        if kind is None and url is None and mostly_watches and "YouTube" in header:
            kind = "video_removed"
        if kind is None:
            counters.other += 1
            continue
        if is_ad and kind in ("video", "song", "video_removed"):
            counters.ads += 1
            continue
        if kind == "song" or (kind == "video" and header == "YouTube Music"):
            out.append(Event("youtube_music", "song", when, None, anchor, channel, source_file=source))
        elif kind == "video":
            # The link text is the exact title (the anchor), whatever the page's language.
            out.append(Event("youtube", "video", when, None, anchor, channel, source_file=source))
        elif kind == "video_removed":
            out.append(Event("youtube", "video", when, None, None, None, source_file=source))
        elif kind == "yt_search":
            if query:
                out.append(Event("youtube", "search", when, None, query, source_file=source))
            else:
                counters.other += 1
        elif kind == "search":
            out.append(Event("google_search", "search", when, None, query, source_file=source))
    return out


def sniff_html(head: bytes) -> bool:
    return b"outer-cell" in head and b"mdl-cell" in head
