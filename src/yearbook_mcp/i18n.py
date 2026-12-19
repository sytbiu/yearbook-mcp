"""English and Chinese text for the report. Every string exists in both languages."""

from __future__ import annotations

import re
from datetime import date
from html import escape

LANGS = ("en", "zh")

PLATFORM = {
    "spotify": ("Spotify", "Spotify"),
    "youtube": ("YouTube", "YouTube"),
    "youtube_music": ("YouTube Music", "YouTube Music"),
    "netflix": ("Netflix", "Netflix"),
    "google_search": ("Google Search", "Google 搜索"),
    "apple_health": ("Apple Health", "Apple 健康"),
}

WORKOUT_ZH = {
    "Running": "跑步", "Walking": "步行", "Cycling": "骑行", "Swimming": "游泳", "Hiking": "徒步",
    "Yoga": "瑜伽", "Elliptical": "椭圆机", "Rowing": "划船", "Dance": "舞蹈", "Pilates": "普拉提",
    "Traditional Strength Training": "力量训练", "Functional Strength Training": "功能性力量训练",
    "High Intensity Interval Training": "高强度间歇训练", "Core Training": "核心训练",
    "Mixed Cardio": "混合有氧", "Stair Climbing": "爬楼梯", "Tennis": "网球", "Basketball": "篮球",
    "Soccer": "足球", "Badminton": "羽毛球", "Table Tennis": "乒乓球", "Climbing": "攀岩",
    "Cooldown": "放松", "Flexibility": "柔韧性训练", "Other": "其他", "Workout": "锻炼",
}

MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
             "October", "November", "December"]
MONTHS_EN_SHORT = [m[:3] for m in MONTHS_EN]
WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

T: dict[str, tuple[str, str]] = {
    "title": ("Your {period}, in data", "你的 {period}，用数据回顾"),
    "subtitle": ("{n} apps, one year. Built on your computer from your own data exports; nothing was uploaded.",
                 "{n} 个应用，一整年。在你自己的电脑上，用你自己的导出数据生成，没有上传任何内容。"),
    "subtitle_one": ("Built on your computer from your own data export; nothing was uploaded.",
                     "在你自己的电脑上，用你自己的导出数据生成，没有上传任何内容。"),
    "lang_button": ("中文", "English"),
    "download_card": ("Download share card", "下载分享卡片"),
    "sec_glance": ("The year at a glance", "一年的节奏"),
    "glance_note": ("Each square is one week of the year. The brighter it is, the more you used that app that week.",
                    "每个方块是一年中的一周。颜色越亮，那一周用这个应用越多。"),
    "sec_months": ("Month by month", "逐月回顾"),
    "sec_day": ("Your day", "你的一天"),
    "day_note": ("When in the day each app had you. Bars show the share of the app's activity in each hour.",
                 "每个应用占据了你一天中的哪些时段。柱子表示该应用每个小时的活动占比。"),
    "sec_top": ("Your top lists", "你的榜单"),
    "sec_moments": ("Moments", "高光时刻"),
    "sec_compare": ("Compared with {year}", "与 {year} 年相比"),
    "sec_card": ("Share card", "分享卡片"),
    "card_note": ("A ready-to-post image of your year. It only shows the numbers above.",
                  "一张可以直接发出去的年度图片，只包含上面已经展示的数字。"),
    "sec_about": ("About this report", "关于这份报告"),
    # headline tiles
    "tile_spotify": ("minutes of music", "分钟音乐"),
    "tile_spotify_sub": ("{plays} plays · {artists} artists", "{plays} 次播放 · {artists} 位艺人"),
    "tile_podcast_sub": ("+ {minutes} min of podcasts", "另有 {minutes} 分钟播客"),
    "tile_youtube": ("videos watched", "个视频"),
    "tile_youtube_sub": ("{channels} channels", "{channels} 个频道"),
    "tile_youtube_music": ("songs played", "首歌"),
    "tile_youtube_music_sub": ("{artists} artists", "{artists} 位艺人"),
    "tile_netflix_hours": ("hours watched", "小时观看"),
    "tile_netflix_views": ("titles watched", "次观看"),
    "tile_netflix_sub": ("{titles} shows and films", "{titles} 部剧集和电影"),
    "tile_search": ("searches", "次搜索"),
    "tile_search_sub": ("busiest at {hour}", "最常在 {hour} 搜索"),
    "tile_steps": ("steps", "步"),
    "tile_steps_sub": ("{avg} a day on average", "平均每天 {avg} 步"),
    "tile_workouts": ("workouts", "次锻炼"),
    "tile_workouts_sub": ("{hours} hours · {km} km", "{hours} 小时 · {km} 公里"),
    # top list headings
    "top_artists": ("Top artists", "最常听的艺人"),
    "top_tracks": ("Top songs", "最常听的歌"),
    "top_podcasts": ("Top podcasts", "最常听的播客"),
    "top_channels": ("Top channels", "最常看的频道"),
    "top_rewatched": ("Watched again and again", "反复看的视频"),
    "top_ytm_artists": ("Top artists on YouTube Music", "YouTube Music 最常听的艺人"),
    "top_shows": ("Top shows and films", "最常看的剧集和电影"),
    "top_workouts": ("Workouts", "锻炼"),
    "top_searches": ("Top searches", "最常搜索"),
    "unit_min": ("{n} min", "{n} 分钟"),
    "unit_plays": ("{n} plays", "{n} 次"),
    "unit_videos": ("{n} videos", "{n} 个视频"),
    "unit_views": ("{n} views", "{n} 次"),
    "unit_times": ("{n}×", "{n} 次"),
    "unit_workouts": ("{n} sessions", "{n} 次"),
    "unit_hours": ("{n} h", "{n} 小时"),
    "episodes": ("{n} episodes", "{n} 集"),
    # months
    "m_artist": ("Top artist", "最常听"),
    "m_channel": ("Top channel", "最常看频道"),
    "m_show": ("On Netflix", "Netflix 在看"),
    "m_ytm": ("YouTube Music", "YouTube Music"),
    "m_steps": ("Steps a day", "日均步数"),
    "m_quiet": ("A quiet month", "安静的一个月"),
    # moments
    "mo_busiest": ("Busiest day", "最忙碌的一天"),
    "mo_busiest_text": ("{date}: {n} songs, videos, episodes and searches in one day.",
                        "{date}：一天里听歌、看视频、追剧和搜索共 {n} 次。"),
    "mo_streak": ("Longest streak", "最长连续天数"),
    "mo_streak_text": ("{n} days in a row on {app}, {start} to {end}.", "在 {app} 上连续 {n} 天，从 {start} 到 {end}。"),
    "mo_binge": ("Biggest binge", "最疯狂的一次追剧"),
    "mo_binge_text": ("{n} episodes of {show} on {date}.", "{date}，一口气看了 {n} 集《{show}》。"),
    "mo_repeat": ("On repeat", "单曲循环"),
    "mo_repeat_text": ("{title} by {artist}, {n} times on {date}.", "{date}，{artist} 的《{title}》播放了 {n} 遍。"),
    "mo_soundtrack": ("Your workout soundtrack", "你的运动歌单"),
    "mo_soundtrack_text": ("Music played during {w} of your {total} workouts. Most of all: {artist}.",
                           "{total} 次锻炼中有 {w} 次在听音乐，听得最多的是 {artist}。"),
    "mo_first_song": ("First song of the year", "今年的第一首歌"),
    "mo_first_song_text": ("{title} by {artist}, {when}.", "{when}，{artist} 的《{title}》。"),
    "mo_new": ("New to you", "今年新发现"),
    "mo_new_text": ("{n} artists you had never played before. The one you played most: {artist}.",
                    "{n} 位以前从没听过的艺人，其中听得最多的是 {artist}。"),
    "mo_night": ("Night owl", "夜猫子指数"),
    "mo_night_text": ("{pct} of everything timed happened between midnight and 5 a.m. Most nocturnal app: {app}.",
                      "有时间记录的活动中，{pct} 发生在凌晨 0 点到 5 点。最常熬夜用的应用：{app}。"),
    "mo_best_steps": ("Most steps in a day", "单日最多步数"),
    "mo_best_steps_text": ("{steps} steps on {date}.", "{date}走了 {steps} 步。"),
    # compare
    "cmp_window": ("Both years are counted over the same dates, {start} to {end}.", "两年都按相同日期统计：{start} 至 {end}。"),
    "cmp_skipped": ("Not compared: {apps}, because the history does not cover the same dates in both years.",
                    "未比较：{apps}，因为两年的历史记录覆盖的日期不同。"),
    "cmp_up": ("up {pct}", "增加 {pct}"),
    "cmp_down": ("down {pct}", "减少 {pct}"),
    "cmp_spotify_music_minutes": ("Minutes of music", "听歌分钟数"),
    "cmp_youtube_videos": ("YouTube videos", "YouTube 视频"),
    "cmp_youtube_music_songs": ("YouTube Music songs", "YouTube Music 歌曲"),
    "cmp_netflix_minutes": ("Netflix minutes", "Netflix 分钟数"),
    "cmp_netflix_views": ("Netflix views", "Netflix 观看次数"),
    "cmp_google_searches": ("Google searches", "Google 搜索"),
    "cmp_steps": ("Steps", "步数"),
    "cmp_workouts": ("Workouts", "锻炼次数"),
    # about
    "about_tz": ("Times are shown in {tz}.", "时间按 {tz} 时区显示。"),
    "about_defs": (
        "A Spotify play is a stream of at least 30 seconds. Daily steps take the larger of your "
        "devices' totals, so an iPhone and a Watch are not counted twice. YouTube exports have no "
        "watch time, so YouTube is counted in videos.",
        "Spotify 播放次数只计入至少 30 秒的播放。每日步数取各设备中较大的一个，避免 iPhone 和手表重复计算。"
        "YouTube 导出数据没有观看时长，所以按视频个数统计。",
    ),
    "about_partial": ("{app} data covers only {start} to {end} of this period.", "{app} 的数据只覆盖本期间的 {start} 至 {end}。"),
    "about_files": ("Files used", "使用的文件"),
    "about_made": ("Made with yearbook-mcp {version}. Your data never left this computer.",
                   "由 yearbook-mcp {version} 生成。你的数据从未离开这台电脑。"),
    "card_spotify": ("minutes of Spotify", "分钟 Spotify"),
    "card_youtube": ("YouTube videos", "个 YouTube 视频"),
    "card_youtube_music": ("songs on YouTube Music", "首 YouTube Music 歌曲"),
    "card_netflix_hours": ("hours of Netflix", "小时 Netflix"),
    "card_netflix_views": ("Netflix titles", "次 Netflix 观看"),
    "card_steps": ("steps", "步"),
    "card_workouts": ("workouts", "次锻炼"),
    "card_search": ("Google searches", "次 Google 搜索"),
    "card_my_year": ("MY {period}", "我的 {period}"),
    "card_in_data": ("in data", "数据年度回顾"),
    "card_footer": ("made locally with yearbook-mcp", "由 yearbook-mcp 在本地生成"),
    "card_top_artist": ("Top artist", "年度艺人"),
    "card_top_channel": ("Top channel", "年度频道"),
    "card_top_show": ("Top show", "年度剧集"),
}


_ONE = re.compile(r"(?<![\d.,])1 (play|video|view|episode|session|artist|channel|song|search|workout|time)s\b")


def tr(key: str, lang: str, **kw) -> str:
    en, zh = T[key]
    text = zh if lang == "zh" else en
    text = text.format(**kw) if kw else text
    if lang == "en":
        text = _ONE.sub(r"1 \1", text)  # "1 sessions" -> "1 session"
    return text


def both(key: str, tag: str = "span", cls: str = "", esc: bool = True, **kw_by_lang) -> str:
    """Render a string in both languages; CSS shows the active one.

    Keyword values may be a (en, zh) tuple when they differ by language. Values are escaped.
    """
    out = []
    for i, lang in enumerate(LANGS):
        kw = {}
        for k, v in kw_by_lang.items():
            val = v[i] if isinstance(v, tuple) else v
            kw[k] = escape(str(val)) if esc else str(val)
        text = tr(key, lang, **kw)
        attr = f' class="{cls}"' if cls else ""
        out.append(f'<{tag} lang="{lang}"{attr}>{text}</{tag}>')
    return "".join(out)


def pair(en: str, zh: str, tag: str = "span", cls: str = "") -> str:
    """Two already-escaped strings, one per language."""
    attr = f' class="{cls}"' if cls else ""
    return f'<{tag} lang="en"{attr}>{en}</{tag}><{tag} lang="zh"{attr}>{zh}</{tag}>'


def fmt_int(n: float) -> str:
    return f"{round(n):,}"


def fmt_big(n: float, lang: str) -> str:
    """12,433 / 2.43M  ·  12,433 / 243.4万"""
    n = float(n)
    if lang == "zh":
        if abs(n) >= 100_000_000:
            return f"{n / 100_000_000:.2f}亿"
        if abs(n) >= 100_000:
            return f"{n / 10_000:.1f}万"
        return fmt_int(n)
    if abs(n) >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    return fmt_int(n)


def fmt_date(d: date, lang: str, weekday: bool = False) -> str:
    if lang == "zh":
        s = f"{d.month}月{d.day}日"
        return s + f"（{WEEKDAYS_ZH[d.weekday()]}）" if weekday else s
    s = f"{MONTHS_EN_SHORT[d.month - 1]} {d.day}"
    return f"{WEEKDAYS_EN[d.weekday()]}, {s}" if weekday else s


def fmt_hour(h: int, lang: str) -> str:
    if lang == "zh":
        return f"{h} 点"
    suffix = "a.m." if h < 12 else "p.m."
    hh = h % 12 or 12
    return f"{hh} {suffix}"


def fmt_pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def month_name(m: int, lang: str, short: bool = False) -> str:
    if lang == "zh":
        return f"{m}月"
    return MONTHS_EN_SHORT[m - 1] if short else MONTHS_EN[m - 1]


def workout(name: str, lang: str) -> str:
    return WORKOUT_ZH.get(name, name) if lang == "zh" else name


def platform(p: str, lang: str) -> str:
    en, zh = PLATFORM[p]
    return zh if lang == "zh" else en
