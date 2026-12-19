"""A single self-contained HTML page: no scripts or fonts from the internet, nothing uploaded.

The page holds English and Chinese side by side and a button switches between them. A share
card (1080 × 1350) is drawn as SVG and can be saved as a PNG by the browser itself.
"""

from __future__ import annotations

from datetime import date, datetime
from html import escape
from typing import Any, Optional

from . import __version__
from . import i18n as L
from .analysis import View, counts_as_activity, summarize, volume
from .model import PLATFORMS

COLORS = {
    "spotify": "#34d399",
    "youtube": "#f87171",
    "youtube_music": "#f472b6",
    "netflix": "#a78bfa",
    "google_search": "#60a5fa",
    "apple_health": "#fbbf24",
}

PRIVACY_MODES = ("share", "full")


def _e(x: Any) -> str:
    return escape(str(x), quote=True)


def _width(s: str) -> float:
    """Rough display width: CJK and full-width characters count double."""
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in s)


def _clip(s: Optional[str], limit: float) -> str:
    s = s or ""
    if _width(s) <= limit:
        return s
    out, w = "", 0.0
    for ch in s:
        cw = 2 if ord(ch) > 0x2E80 else 1
        if w + cw > limit - 1:
            break
        out += ch
        w += cw
    return out.rstrip() + "…"


# ------------------------------------------------------------------------------------- charts


def weekly(view: View) -> dict[str, list[float]]:
    n_weeks = (view.end - view.start).days // 7 + 1
    out: dict[str, list[float]] = {}
    for p in PLATFORMS:
        vals = [0.0] * n_weeks
        has = False
        for i in view.items:
            if i.event.platform != p:
                continue
            if p != "spotify" and not counts_as_activity(i.event):
                continue
            if p == "youtube" and i.event.kind != "video":
                continue
            vals[(i.day - view.start).days // 7] += volume(i.event)
            has = True
        if p == "apple_health" and view.steps:
            vals = [0.0] * n_weeks  # steps make a steadier picture than workouts
            for d, v in view.steps.items():
                vals[(d - view.start).days // 7] += v
            has = True
        if has:
            out[p] = vals
    return out


def year_strip(view: View) -> str:
    rows = weekly(view)
    if not rows:
        return ""
    n = len(next(iter(rows.values())))
    label_w, cell, gap, top = 132, 14, 3, 26
    width = label_w + n * (cell + gap)
    height = top + len(rows) * (cell + 12) + 4
    cov = {}
    for p in rows:
        days = [i.day for i in view.items if i.event.platform == p] + (list(view.steps) if p == "apple_health" else [])
        cov[p] = ((min(days) - view.start).days // 7, (max(days) - view.start).days // 7)
    parts = [f'<svg class="strip" viewBox="0 0 {width} {height}" role="img" xmlns="http://www.w3.org/2000/svg">']
    # month labels
    for m in range(1, 13):
        try:
            d = date(view.start.year, m, 1)
        except ValueError:
            continue
        if not (view.start <= d <= view.end):
            continue
        x = label_w + ((d - view.start).days // 7) * (cell + gap)
        parts.append(f'<text x="{x}" y="14" class="axis"><tspan lang="en">{L.month_name(m, "en", True)}</tspan>'
                     f'<tspan lang="zh">{L.month_name(m, "zh")}</tspan></text>')
    for r, (p, vals) in enumerate(rows.items()):
        y = top + r * (cell + 12)
        parts.append(f'<text x="0" y="{y + cell - 2}" class="rowlabel"><tspan lang="en">{_e(L.platform(p, "en"))}</tspan>'
                     f'<tspan lang="zh">{_e(L.platform(p, "zh"))}</tspan></text>')
        peak = max(vals) or 1
        lo, hi = cov[p]
        for w, v in enumerate(vals):
            x = label_w + w * (cell + gap)
            if w < lo or w > hi:
                parts.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3" class="nodata"/>')
                continue
            op = 0.08 if v <= 0 else 0.16 + 0.84 * (v / peak) ** 1.3
            parts.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3" fill="{COLORS[p]}" fill-opacity="{op:.2f}"/>')
    parts.append("</svg>")
    return "".join(parts)


def hour_chart(hours: dict[str, list[int]]) -> str:
    if not hours:
        return ""
    label_w, bar, gap, row_h = 132, 26, 6, 54
    width = label_w + 24 * (bar + gap)
    height = len(hours) * row_h + 24
    parts = [f'<svg class="hours" viewBox="0 0 {width} {height}" role="img" xmlns="http://www.w3.org/2000/svg">']
    for r, (p, counts) in enumerate(hours.items()):
        y0 = r * row_h
        peak = max(counts) or 1
        parts.append(f'<text x="0" y="{y0 + row_h - 18}" class="rowlabel"><tspan lang="en">{_e(L.platform(p, "en"))}</tspan>'
                     f'<tspan lang="zh">{_e(L.platform(p, "zh"))}</tspan></text>')
        for h, c in enumerate(counts):
            bh = max(2.0, (row_h - 18) * c / peak) if c else 2.0
            x = label_w + h * (bar + gap)
            op = 0.25 if c == 0 else 0.45 + 0.55 * c / peak
            parts.append(f'<rect x="{x}" y="{y0 + row_h - 14 - bh:.1f}" width="{bar}" height="{bh:.1f}" rx="3" '
                         f'fill="{COLORS[p]}" fill-opacity="{op:.2f}"/>')
    yb = height - 4
    for h in (0, 6, 12, 18, 23):
        x = label_w + h * (bar + gap) + bar / 2
        parts.append(f'<text x="{x}" y="{yb}" class="axis" text-anchor="middle">{h}:00</text>')
    parts.append("</svg>")
    return "".join(parts)


# ------------------------------------------------------------------------------------ helpers


def _bars(rows: list[tuple[str, str, float, str, str]], color: str) -> str:
    """rows: (name html, sub html, value, value label en, value label zh)."""
    if not rows:
        return ""
    peak = max(v for _, _, v, _, _ in rows) or 1
    out = ['<ol class="bars">']
    for name, sub, v, en, zh in rows:
        pct = max(4, 100 * v / peak)
        out.append(
            f'<li><div class="bar-head"><span class="bar-name">{name}</span>'
            f'<span class="bar-value">{L.pair(en, zh)}</span></div>'
            + (f'<div class="bar-sub">{sub}</div>' if sub else "")
            + f'<div class="bar-track"><div class="bar-fill" style="width:{pct:.1f}%;background:{color}"></div></div></li>'
        )
    out.append("</ol>")
    return "".join(out)


def _card(title_key: str, body: str, color: str, **kw) -> str:
    return (f'<div class="card"><h3 style="--c:{color}">{L.both(title_key, **kw)}</h3>{body}</div>')


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _both_date(s: str, weekday: bool = False) -> tuple[str, str]:
    d = _d(s)
    return L.fmt_date(d, "en", weekday), L.fmt_date(d, "zh", weekday)


# ------------------------------------------------------------------------------------ sections


def tiles(s: dict) -> str:
    out = []

    def tile(p: str, big_en: str, big_zh: str, key: str, sub_key: Optional[str], **kw):
        sub = f'<div class="tile-sub">{L.both(sub_key, **kw)}</div>' if sub_key else ""
        out.append(
            f'<div class="tile" style="--c:{COLORS[p]}"><div class="tile-app">{L.pair(_e(L.platform(p, "en")), _e(L.platform(p, "zh")))}</div>'
            f'<div class="tile-big">{L.pair(big_en, big_zh)}</div><div class="tile-label">{L.both(key)}</div>{sub}</div>'
        )

    sp = s.get("spotify")
    if sp:
        tile("spotify", L.fmt_int(sp["music_minutes"]), L.fmt_int(sp["music_minutes"]), "tile_spotify",
             "tile_spotify_sub", plays=L.fmt_int(sp["plays"]), artists=L.fmt_int(sp["distinct_artists"]))
    yt = s.get("youtube")
    if yt:
        tile("youtube", L.fmt_int(yt["videos"]), L.fmt_int(yt["videos"]), "tile_youtube", "tile_youtube_sub",
             channels=L.fmt_int(yt["distinct_channels"]))
    ym = s.get("youtube_music")
    if ym:
        tile("youtube_music", L.fmt_int(ym["songs_played"]), L.fmt_int(ym["songs_played"]), "tile_youtube_music",
             "tile_youtube_music_sub", artists=L.fmt_int(ym["distinct_artists"]))
    nf = s.get("netflix")
    if nf:
        if "minutes" in nf:
            h = f"{nf['minutes'] / 60:,.0f}"
            tile("netflix", h, h, "tile_netflix_hours", "tile_netflix_sub", titles=L.fmt_int(nf["distinct_titles"]))
        else:
            tile("netflix", L.fmt_int(nf["views"]), L.fmt_int(nf["views"]), "tile_netflix_views", "tile_netflix_sub",
                 titles=L.fmt_int(nf["distinct_titles"]))
    gs = s.get("google_search")
    if gs:
        peak = s["moments"].get("peak_hours", {}).get("google_search")
        if peak is not None:
            tile("google_search", L.fmt_int(gs["searches"]), L.fmt_int(gs["searches"]), "tile_search", "tile_search_sub",
                 hour=(L.fmt_hour(peak, "en"), L.fmt_hour(peak, "zh")))
        else:
            tile("google_search", L.fmt_int(gs["searches"]), L.fmt_int(gs["searches"]), "tile_search", None)
    ah = s.get("apple_health")
    if ah and "steps" in ah:
        tile("apple_health", L.fmt_big(ah["steps"], "en"), L.fmt_big(ah["steps"], "zh"), "tile_steps", "tile_steps_sub",
             avg=L.fmt_int(ah["average_steps_per_day"]))
    if ah and ah.get("workouts"):
        hours = f"{ah['workout_minutes'] / 60:,.0f}"
        tile("apple_health", L.fmt_int(ah["workouts"]), L.fmt_int(ah["workouts"]), "tile_workouts", "tile_workouts_sub",
             hours=hours, km=f"{ah['workout_km']:,.0f}")
    return f'<div class="tiles">{"".join(out)}</div>'


def months_grid(view: View, s: dict) -> str:
    by_month = {row["month"]: row for row in s["months"]}
    cards = []
    d = date(view.start.year, view.start.month, 1)
    while d <= view.end:
        key = f"{d.year:04d}-{d.month:02d}"
        row = by_month.get(key, {})
        lines = []

        def line(p: str, label_key: str, value: str):
            lines.append(f'<li style="--c:{COLORS[p]}"><span class="ml">{L.both(label_key)}</span>'
                         f'<span class="mv">{value}</span></li>')

        if row.get("top_artist"):
            line("spotify", "m_artist", _e(_clip(row["top_artist"], 28)))
        elif row.get("top_music_artist"):
            line("youtube_music", "m_ytm", _e(_clip(row["top_music_artist"], 28)))
        if row.get("top_channel"):
            line("youtube", "m_channel", _e(_clip(row["top_channel"], 28)))
        if row.get("top_show"):
            line("netflix", "m_show", _e(_clip(row["top_show"], 28)))
        if row.get("average_steps"):
            line("apple_health", "m_steps", L.fmt_int(row["average_steps"]))
        body = f'<ul>{"".join(lines)}</ul>' if lines else f'<p class="muted">{L.both("m_quiet")}</p>'
        label = L.pair(L.month_name(d.month, "en"), L.month_name(d.month, "zh"))
        year_suffix = f" {d.year}" if view.start.year != view.end.year else ""
        cards.append(f'<div class="month"><h4>{label}{year_suffix}</h4>{body}</div>')
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return f'<div class="months">{"".join(cards)}</div>'


def top_lists(s: dict, include_search_terms: bool) -> str:
    cards = []
    sp = s.get("spotify")
    if sp and sp["top_artists"]:
        rows = [(_e(a["name"]), "", a["minutes"], L.tr("unit_min", "en", n=L.fmt_int(a["minutes"])),
                 L.tr("unit_min", "zh", n=L.fmt_int(a["minutes"]))) for a in sp["top_artists"]]
        cards.append(_card("top_artists", _bars(rows, COLORS["spotify"]), COLORS["spotify"]))
    if sp and sp["top_tracks"]:
        rows = [(_e(t["title"]), _e(t["artist"] or ""), t["plays"], L.tr("unit_plays", "en", n=L.fmt_int(t["plays"])),
                 L.tr("unit_plays", "zh", n=L.fmt_int(t["plays"]))) for t in sp["top_tracks"]]
        cards.append(_card("top_tracks", _bars(rows, COLORS["spotify"]), COLORS["spotify"]))
    if sp and sp["top_podcasts"]:
        rows = [(_e(a["name"]), "", a["minutes"], L.tr("unit_min", "en", n=L.fmt_int(a["minutes"])),
                 L.tr("unit_min", "zh", n=L.fmt_int(a["minutes"]))) for a in sp["top_podcasts"]]
        cards.append(_card("top_podcasts", _bars(rows, COLORS["spotify"]), COLORS["spotify"]))
    yt = s.get("youtube")
    if yt and yt["top_channels"]:
        rows = [(_e(c["name"]), "", c["videos"], L.tr("unit_videos", "en", n=L.fmt_int(c["videos"])),
                 L.tr("unit_videos", "zh", n=L.fmt_int(c["videos"]))) for c in yt["top_channels"]]
        cards.append(_card("top_channels", _bars(rows, COLORS["youtube"]), COLORS["youtube"]))
    if yt and yt["most_rewatched"]:
        rows = [(_e(v["title"]), _e(v["channel"] or ""), v["views"], L.tr("unit_times", "en", n=v["views"]),
                 L.tr("unit_times", "zh", n=v["views"])) for v in yt["most_rewatched"]]
        cards.append(_card("top_rewatched", _bars(rows, COLORS["youtube"]), COLORS["youtube"]))
    ym = s.get("youtube_music")
    if ym and ym["top_artists"]:
        rows = [(_e(a["name"]), "", a["plays"], L.tr("unit_plays", "en", n=a["plays"]), L.tr("unit_plays", "zh", n=a["plays"]))
                for a in ym["top_artists"]]
        cards.append(_card("top_ytm_artists", _bars(rows, COLORS["youtube_music"]), COLORS["youtube_music"]))
    nf = s.get("netflix")
    if nf and nf["top_shows"]:
        rows = []
        for sh in nf["top_shows"]:
            sub_en = L.tr("episodes", "en", n=sh["episodes"]) if sh.get("episodes") else ""
            sub_zh = L.tr("episodes", "zh", n=sh["episodes"]) if sh.get("episodes") else ""
            sub = L.pair(sub_en, sub_zh) if sub_en else ""
            if "minutes" in sh:
                hrs = f"{sh['minutes'] / 60:,.1f}"
                rows.append((_e(sh["show"]), sub, sh["minutes"], L.tr("unit_hours", "en", n=hrs), L.tr("unit_hours", "zh", n=hrs)))
            else:
                rows.append((_e(sh["show"]), sub, sh["views"], L.tr("unit_views", "en", n=sh["views"]), L.tr("unit_views", "zh", n=sh["views"])))
        cards.append(_card("top_shows", _bars(rows, COLORS["netflix"]), COLORS["netflix"]))
    ah = s.get("apple_health")
    if ah and ah.get("workouts_by_type"):
        rows = []
        for w in ah["workouts_by_type"]:
            sub = L.pair(f"{w['km']:,.0f} km", f"{w['km']:,.0f} 公里") if w["km"] else ""
            rows.append((L.pair(_e(L.workout(w["type"], "en")), _e(L.workout(w["type"], "zh"))), sub, w["count"],
                         L.tr("unit_workouts", "en", n=w["count"]), L.tr("unit_workouts", "zh", n=w["count"])))
        cards.append(_card("top_workouts", _bars(rows, COLORS["apple_health"]), COLORS["apple_health"]))
    gs = s.get("google_search")
    if include_search_terms and gs and gs.get("top_searches"):
        rows = [(_e(q["query"]), "", q["count"], L.tr("unit_times", "en", n=q["count"]), L.tr("unit_times", "zh", n=q["count"]))
                for q in gs["top_searches"]]
        cards.append(_card("top_searches", _bars(rows, COLORS["google_search"]), COLORS["google_search"]))
    return f'<div class="grid">{"".join(cards)}</div>' if cards else ""


def _moment(title_key: str, text_key: str, color: str, **kw) -> str:
    return (f'<div class="moment" style="--c:{color}"><h3>{L.both(title_key)}</h3>'
            f'<p>{L.both(text_key, **kw)}</p></div>')


def moments_html(s: dict) -> str:
    m = s["moments"]
    out = []
    if m.get("busiest_day"):
        b = m["busiest_day"]
        top_p = max(b["by_platform"], key=b["by_platform"].get)
        out.append(_moment("mo_busiest", "mo_busiest_text", COLORS[top_p], date=_both_date(b["date"], True), n=b["total"]))
    nf = s.get("netflix")
    if nf and nf.get("biggest_binge"):
        b = nf["biggest_binge"]
        out.append(_moment("mo_binge", "mo_binge_text", COLORS["netflix"], n=b["episodes"], show=b["show"], date=_both_date(b["date"], True)))
    if m.get("on_repeat"):
        r = m["on_repeat"]
        out.append(_moment("mo_repeat", "mo_repeat_text", COLORS["spotify"], title=r["title"], artist=r["artist"] or "?",
                           n=r["plays"], date=_both_date(r["date"])))
    ws = m.get("workout_soundtrack")
    if ws and ws.get("workouts_with_music") and ws.get("top_artists"):
        out.append(_moment("mo_soundtrack", "mo_soundtrack_text", COLORS["apple_health"], w=ws["workouts_with_music"],
                           total=ws["workouts"], artist=ws["top_artists"][0]["name"]))
    sp = s.get("spotify")
    if sp and sp.get("new_artists") and sp.get("top_new_artists"):
        out.append(_moment("mo_new", "mo_new_text", COLORS["spotify"], n=sp["new_artists"], artist=sp["top_new_artists"][0]["name"]))
    streaks = {p: v for p, v in (m.get("longest_streaks") or {}).items() if p != "apple_health"}
    if streaks:
        p, st = max(streaks.items(), key=lambda kv: (kv[1]["days"], -PLATFORMS.index(kv[0])))
        out.append(_moment("mo_streak", "mo_streak_text", COLORS[p], n=st["days"], app=(L.platform(p, "en"), L.platform(p, "zh")),
                           start=_both_date(st["from"]), end=_both_date(st["to"])))
    if m.get("night_owl_share") is not None and m.get("night_owl_by_platform"):
        p = max(m["night_owl_by_platform"], key=m["night_owl_by_platform"].get)
        out.append(_moment("mo_night", "mo_night_text", COLORS[p], pct=L.fmt_pct(m["night_owl_share"]),
                           app=(L.platform(p, "en"), L.platform(p, "zh"))))
    ah = s.get("apple_health")
    if ah and ah.get("best_step_day"):
        b = ah["best_step_day"]
        out.append(_moment("mo_best_steps", "mo_best_steps_text", COLORS["apple_health"], steps=L.fmt_int(b["steps"]),
                           date=_both_date(b["date"], True)))
    if m.get("first_song"):
        f = m["first_song"]
        when = datetime.fromisoformat(f["at"])
        out.append(_moment("mo_first_song", "mo_first_song_text", COLORS["spotify"], title=f["title"], artist=f["artist"] or "?",
                           when=(L.fmt_date(when.date(), "en") + f", {when:%H:%M}", L.fmt_date(when.date(), "zh") + f" {when:%H:%M}")))
    return f'<div class="moments">{"".join(out)}</div>' if out else ""


def compare_html(s: dict) -> str:
    c = s.get("compared_with_previous_year")
    if not c:
        return ""
    rows = []
    for key, v in c["changes"].items():
        label_key = f"cmp_{key}"
        if label_key not in L.T:
            continue
        pct = v["change_pct"]
        arrow_key = "cmp_up" if pct >= 0 else "cmp_down"
        cls = "up" if pct >= 0 else "down"
        rows.append(
            f'<li><span class="cl">{L.both(label_key)}</span><span class="cv">{L.fmt_int(v["last_year"])} → {L.fmt_int(v["this_year"])}</span>'
            f'<span class="cp {cls}">{L.both(arrow_key, pct=f"{abs(pct):.0f}%")}</span></li>'
        )
    if not rows:
        return ""
    md = lambda x: date(2000, int(x[:2]), int(x[3:]))  # noqa: E731  month-day only
    note = ""
    if c["from"] != "01-01" or c["through"] != "12-31":
        a, b = md(c["from"]), md(c["through"])
        note = f'<p class="note">{L.both("cmp_window", start=(L.fmt_date(a, "en"), L.fmt_date(a, "zh")), end=(L.fmt_date(b, "en"), L.fmt_date(b, "zh")))}</p>'
    if c.get("not_compared"):
        names = c["not_compared"]
        zh = [L.platform(k, "zh") for k, v in L.PLATFORM.items() if v[0] in names]
        note += f'<p class="note">{L.both("cmp_skipped", apps=(", ".join(names), "、".join(zh)))}</p>'
    return (f'<section><h2>{L.both("sec_compare", year=c["year"])}</h2>{note}'
            f'<ul class="compare">{"".join(rows)}</ul></section>')


def share_card(s: dict, lang: str) -> str:
    W, H = 1080, 1350
    period = s["period"]
    stats: list[tuple[str, str, str]] = []  # (platform, number, label)
    sp, yt, ym, nf, gs, ah = (s.get(k) for k in ("spotify", "youtube", "youtube_music", "netflix", "google_search", "apple_health"))
    if sp:
        stats.append(("spotify", L.fmt_big(sp["music_minutes"], lang), L.tr("card_spotify", lang)))
    if yt:
        stats.append(("youtube", L.fmt_big(yt["videos"], lang), L.tr("card_youtube", lang)))
    if ym:
        stats.append(("youtube_music", L.fmt_big(ym["songs_played"], lang), L.tr("card_youtube_music", lang)))
    if nf:
        if "minutes" in nf:
            stats.append(("netflix", f"{nf['minutes'] / 60:,.0f}", L.tr("card_netflix_hours", lang)))
        else:
            stats.append(("netflix", L.fmt_big(nf["views"], lang), L.tr("card_netflix_views", lang)))
    if ah and "steps" in ah:
        stats.append(("apple_health", L.fmt_big(ah["steps"], lang), L.tr("card_steps", lang)))
    elif ah and ah.get("workouts"):
        stats.append(("apple_health", L.fmt_int(ah["workouts"]), L.tr("card_workouts", lang)))
    if gs and len(stats) < 5:
        stats.append(("google_search", L.fmt_big(gs["searches"], lang), L.tr("card_search", lang)))
    stats = stats[:5]
    favs: list[tuple[str, str, str]] = []
    if sp and sp["top_artists"]:
        favs.append(("spotify", L.tr("card_top_artist", lang), sp["top_artists"][0]["name"]))
    elif ym and ym["top_artists"]:
        favs.append(("youtube_music", L.tr("card_top_artist", lang), ym["top_artists"][0]["name"]))
    if yt and yt["top_channels"]:
        favs.append(("youtube", L.tr("card_top_channel", lang), yt["top_channels"][0]["name"]))
    if nf and nf["top_shows"]:
        favs.append(("netflix", L.tr("card_top_show", lang), nf["top_shows"][0]["show"]))
    font = ("-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', "
            "'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans SC', Roboto, Helvetica, Arial, sans-serif")
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{_e(font)}">',
         '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1d1340"/>'
         '<stop offset="0.55" stop-color="#0f0d1f"/><stop offset="1" stop-color="#07070d"/></linearGradient>'
         '<radialGradient id="g1"><stop offset="0" stop-color="#7c3aed" stop-opacity="0.55"/><stop offset="1" stop-color="#7c3aed" stop-opacity="0"/></radialGradient>'
         '<radialGradient id="g2"><stop offset="0" stop-color="#10b981" stop-opacity="0.35"/><stop offset="1" stop-color="#10b981" stop-opacity="0"/></radialGradient>'
         '</defs>',
         f'<rect width="{W}" height="{H}" fill="url(#bg)"/>',
         '<circle cx="930" cy="170" r="420" fill="url(#g1)"/><circle cx="90" cy="1230" r="460" fill="url(#g2)"/>']
    # colour band made of the apps in the card
    band_apps = [st[0] for st in stats] or ["spotify"]
    seg = (W - 160) / len(band_apps)
    for i, app in enumerate(band_apps):
        p.append(f'<rect x="{80 + i * seg:.1f}" y="96" width="{seg - 8:.1f}" height="10" rx="5" fill="{COLORS[app]}"/>')
    title = L.tr("card_my_year", lang, period=period)
    size = 150 if _width(title) <= 9 else 112
    p.append(f'<text x="80" y="{150 + size}" font-size="{size}" font-weight="800" fill="#ffffff" letter-spacing="-2">{_e(title)}</text>')
    p.append(f'<text x="84" y="{230 + size}" font-size="44" fill="#c4b5fd" font-weight="500">{_e(L.tr("card_in_data", lang))}</text>')
    y = 500
    for app, num, label in stats:
        p.append(f'<circle cx="98" cy="{y - 24}" r="13" fill="{COLORS[app]}"/>')
        p.append(f'<text x="136" y="{y}" fill="#ffffff"><tspan font-size="74" font-weight="800">{_e(num)}</tspan>'
                 f'<tspan dx="18" font-size="36" fill="#cbd5e1">{_e(label)}</tspan></text>')
        y += 96
    y = max(y + 30, 930)
    for app, label, value in favs:
        p.append(f'<text x="80" y="{y}" font-size="28" fill="{COLORS[app]}" font-weight="600">{_e(label)}</text>')
        p.append(f'<text x="80" y="{y + 44}" font-size="40" fill="#ffffff" font-weight="700">{_e(_clip(value, 40))}</text>')
        y += 92
    p.append(f'<text x="80" y="{H - 48}" font-size="26" fill="#8b8ba7">{_e(L.tr("card_footer", lang))}</text>')
    p.append("</svg>")
    return "".join(p)


def about_html(view: View, s: dict, privacy: str) -> str:
    items = [f'<p>{L.both("about_tz", tz=view.tz_label)}</p>', f'<p>{L.both("about_defs")}</p>']
    for p, info in s["coverage"].items():
        if info.get("partial"):
            items.append(f'<p>{L.both("about_partial", app=(L.platform(p, "en"), L.platform(p, "zh")), start=_both_date(info["first"]), end=_both_date(info["last"]))}</p>')
    if privacy == "full":
        used = [f for f in view.ds.files if f.status == "used"]
        if used:
            lis = "".join(f'<li><code>{_e(f.name)}</code> <span class="muted">{_e(f.note or "")}</span></li>' for f in used)
            items.append(f'<details><summary>{L.both("about_files")}</summary><ul class="files">{lis}</ul></details>')
    items.append(f'<p class="muted">{L.both("about_made", version=__version__)}</p>')
    return "".join(items)


# --------------------------------------------------------------------------------------- page

CSS = """
:root{--bg:#09090f;--card:#13131d;--line:rgba(255,255,255,.07);--text:#f3f3f8;--muted:#9696ae;}
*{box-sizing:border-box}
html{background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC","Noto Sans SC",Roboto,Helvetica,Arial,sans-serif;line-height:1.5;-webkit-font-smoothing:antialiased}
body{margin:0;background:radial-gradient(1200px 600px at 85% -10%,rgba(124,58,237,.22),transparent 60%),radial-gradient(900px 500px at -10% 30%,rgba(16,185,129,.10),transparent 60%);min-height:100vh}
html[data-lang=en] [lang=zh],html[data-lang=zh] [lang=en]{display:none}
main{max-width:1120px;margin:0 auto;padding:28px 24px 64px}
.topbar{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:40px}
.brand{font-weight:700;letter-spacing:.02em;color:var(--muted);font-size:14px}
.brand b{color:var(--text)}
.actions{display:flex;gap:8px}
button{font:inherit;font-size:14px;color:var(--text);background:rgba(255,255,255,.06);border:1px solid var(--line);border-radius:999px;padding:8px 16px;cursor:pointer}
button:hover{background:rgba(255,255,255,.12)}
h1{font-size:clamp(40px,7vw,76px);line-height:1.02;margin:0 0 14px;letter-spacing:-.03em;font-weight:800}
h1 .yr{background:linear-gradient(90deg,#c4b5fd,#34d399 60%,#fbbf24);-webkit-background-clip:text;background-clip:text;color:transparent}
.lede{color:var(--muted);font-size:18px;max-width:680px;margin:0 0 36px}
section{margin-top:64px}
h2{font-size:26px;margin:0 0 6px;letter-spacing:-.01em}
.note{color:var(--muted);margin:0 0 20px;font-size:15px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:14px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:18px 20px;position:relative;overflow:hidden}
.tile:before{content:"";position:absolute;inset:0 0 auto 0;height:4px;background:var(--c)}
.tile-app{font-size:13px;color:var(--c);font-weight:600;letter-spacing:.02em}
.tile-big{font-size:40px;font-weight:800;letter-spacing:-.02em;margin-top:6px;line-height:1.1}
.tile-label{color:var(--text);font-size:15px}
.tile-sub{color:var(--muted);font-size:13px;margin-top:6px}
.chart{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:20px;overflow-x:auto}
svg.strip,svg.hours{width:100%;min-width:720px;height:auto;display:block}
svg .axis{fill:#7b7b93;font-size:11px}
svg .rowlabel{fill:#d4d4e0;font-size:13px;font-weight:600}
svg .nodata{fill:none;stroke:rgba(255,255,255,.06)}
.months{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.month{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px 16px}
.month h4{margin:0 0 8px;font-size:16px}
.month ul{list-style:none;margin:0;padding:0}
.month li{display:flex;justify-content:space-between;gap:10px;font-size:13.5px;padding:3px 0;border-top:1px solid var(--line)}
.month li:first-child{border-top:0}
.ml{color:var(--muted);white-space:nowrap;padding-left:14px;position:relative}
.ml:before{content:"";position:absolute;left:0;top:.55em;width:7px;height:7px;border-radius:50%;background:var(--c)}
.mv{text-align:right;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:18px 20px}
.card h3{margin:0 0 12px;font-size:16px;display:flex;align-items:center;gap:8px}
.card h3:before{content:"";width:10px;height:10px;border-radius:3px;background:var(--c)}
.bars{list-style:none;margin:0;padding:0;counter-reset:r}
.bars li{counter-increment:r;padding:7px 0}
.bar-head{display:flex;justify-content:space-between;gap:12px;font-size:14.5px}
.bar-name{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bar-name:before{content:counter(r);display:inline-block;width:1.6em;color:var(--muted);font-weight:500}
.bar-value{color:var(--muted);white-space:nowrap;font-variant-numeric:tabular-nums}
.bar-sub{color:var(--muted);font-size:12.5px;margin-left:1.6em}
.bar-track{height:6px;background:rgba(255,255,255,.05);border-radius:3px;margin:5px 0 0 1.6em}
.bar-fill{height:100%;border-radius:3px;opacity:.9}
.moments{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px}
.moment{background:linear-gradient(160deg,color-mix(in srgb,var(--c) 22%,var(--card)),var(--card) 70%);border:1px solid var(--line);border-radius:20px;padding:18px 20px}
.moment h3{margin:0 0 6px;font-size:13px;color:var(--c);text-transform:uppercase;letter-spacing:.08em}
.moment p{margin:0;font-size:17px;font-weight:600;line-height:1.4}
.compare{list-style:none;padding:0;margin:0;background:var(--card);border:1px solid var(--line);border-radius:20px}
.compare li{display:grid;grid-template-columns:1.4fr 1fr .8fr;gap:12px;padding:12px 20px;border-top:1px solid var(--line);font-size:15px}
.compare li:first-child{border-top:0}
.cv{color:var(--muted);font-variant-numeric:tabular-nums}
.cp{text-align:right;font-weight:700}.cp.up{color:#34d399}.cp.down{color:#f87171}
.cardwrap{display:flex;gap:24px;align-items:flex-start;flex-wrap:wrap}
.cardwrap .sharecard{width:min(380px,100%);border-radius:22px;overflow:hidden;border:1px solid var(--line);box-shadow:0 20px 60px rgba(0,0,0,.45)}
.cardwrap svg{display:block;width:100%;height:auto}
.about p{color:var(--muted);max-width:760px;margin:0 0 10px}
.muted{color:var(--muted)}
.files{font-size:13px;color:var(--muted)}
code{font-size:12.5px;color:#d4d4e0}
details summary{cursor:pointer;color:var(--text);margin:10px 0}
@media (max-width:640px){main{padding:20px 14px 48px}.tile-big{font-size:32px}.compare li{grid-template-columns:1fr 1fr}.cp{grid-column:span 2;text-align:left}}
@media print{body{background:none}button{display:none}}
"""

JS = """
(function(){
  var root=document.documentElement;
  if(location.hash==='#zh'||location.hash==='#en'){root.setAttribute('data-lang',location.hash.slice(1));}
  document.getElementById('lang').addEventListener('click',function(){
    root.setAttribute('data-lang', root.getAttribute('data-lang')==='zh'?'en':'zh');
  });
  document.getElementById('dl').addEventListener('click',function(){
    var lang=root.getAttribute('data-lang');
    var svg=document.querySelector('.sharecard[lang="'+lang+'"] svg');
    var xml=new XMLSerializer().serializeToString(svg);
    var img=new Image();
    img.onload=function(){
      var c=document.createElement('canvas');c.width=1080;c.height=1350;
      c.getContext('2d').drawImage(img,0,0,1080,1350);
      c.toBlob(function(b){
        var a=document.createElement('a');a.href=URL.createObjectURL(b);
        a.download='my-year-'+lang+'.png';document.body.appendChild(a);a.click();a.remove();
      },'image/png');
    };
    img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(xml);
  });
})();
"""


def render(view: View, lang: str = "en", privacy: str = "share", include_search_terms: bool = False,
           summary: Optional[dict] = None) -> str:
    if lang not in L.LANGS:
        raise ValueError("lang must be 'en' or 'zh'")
    if privacy not in PRIVACY_MODES:
        raise ValueError("privacy must be 'share' or 'full'")
    s = summary or summarize(view, top_n=5, include_search_terms=include_search_terms)
    n_apps = len(s["platforms"])
    period = s["period"]
    title_html = L.pair(
        L.tr("title", "en", period=f'<span class="yr">{_e(period)}</span>'),
        L.tr("title", "zh", period=f'<span class="yr">{_e(period)}</span>'),
    )
    lede = L.both("subtitle", n=n_apps) if n_apps > 1 else L.both("subtitle_one")
    sections = [f'<section style="margin-top:0">{tiles(s)}</section>']
    strip = year_strip(view)
    if strip:
        sections.append(f'<section><h2>{L.both("sec_glance")}</h2><p class="note">{L.both("glance_note")}</p>'
                        f'<div class="chart">{strip}</div></section>')
    sections.append(f'<section><h2>{L.both("sec_months")}</h2>{months_grid(view, s)}</section>')
    hrs = hour_chart(s["hours"])
    if hrs:
        sections.append(f'<section><h2>{L.both("sec_day")}</h2><p class="note">{L.both("day_note")}</p>'
                        f'<div class="chart">{hrs}</div></section>')
    tl = top_lists(s, include_search_terms)
    if tl:
        sections.append(f'<section><h2>{L.both("sec_top")}</h2>{tl}</section>')
    mo = moments_html(s)
    if mo:
        sections.append(f'<section><h2>{L.both("sec_moments")}</h2>{mo}</section>')
    cmp = compare_html(s)
    if cmp:
        sections.append(cmp)
    cards = "".join(f'<div class="sharecard" lang="{lg}">{share_card(s, lg)}</div>' for lg in L.LANGS)
    sections.append(f'<section><h2>{L.both("sec_card")}</h2><p class="note">{L.both("card_note")}</p>'
                    f'<div class="cardwrap">{cards}</div></section>')
    sections.append(f'<section class="about"><h2>{L.both("sec_about")}</h2>{about_html(view, s, privacy)}</section>')
    page_title = f"{period} · yearbook"
    return (
        f'<!DOCTYPE html>\n<html lang="{"zh-CN" if lang == "zh" else "en"}" data-lang="{lang}"><head><meta charset="utf-8"><meta name="generator" content="yearbook-mcp">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; '
        f'script-src \'unsafe-inline\'; img-src data: blob:">'
        f'<title>{_e(page_title)}</title><style>{CSS}</style></head><body><main>'
        f'<div class="topbar"><div class="brand"><b>yearbook</b> · {_e(period)}</div><div class="actions">'
        f'<button id="lang" type="button">{L.pair(L.tr("lang_button", "en"), L.tr("lang_button", "zh"))}</button>'
        f'<button id="dl" type="button">{L.both("download_card")}</button></div></div>'
        f'<h1>{title_html}</h1><p class="lede">{lede}</p>'
        + "".join(sections)
        + f'</main><script>{JS}</script></body></html>\n'
    )

