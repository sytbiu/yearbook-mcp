---
name: yearbook
description: Make someone's year in review from their own data exports (Spotify, YouTube, YouTube Music, Google Search, Netflix, Apple Health) with the yearbook MCP tools, answer follow-up questions about it, and build a shareable English/Chinese report page. Use when the user asks for their "Wrapped", a year in review, listening or watching stats across apps, or 年度总结 / 年度回顾.
---

# Year in review with yearbook

The yearbook MCP server reads data exports on the user's own computer. Nothing is uploaded
by the tools, but what they return comes to you, so treat titles and search terms as
personal.

## Flow

1. **Find the files.** Ask where the exports are (a folder, zips, single files). If they have
   none, call `export_guide` (with `lang: "zh"` for Chinese speakers) and tell them which
   exports are quick (Apple Health, Netflix's simple CSV, Google Takeout) and which can take
   weeks (Spotify's extended history, Netflix's full download).
2. **Ask for the timezone** if you don't know it. Hours and dates depend on it; pass an IANA
   name such as `Asia/Shanghai` or `America/New_York`.
3. **Scan.** Call `scan_exports`. Tell the user in a sentence what was found and point out
   anything skipped, any warning, and Netflix profiles. If several profiles exist, ask which
   one is theirs and pass `netflix_profile` from then on.
4. **Summarise.** Call `year_in_review`. Tell the story in a few short paragraphs, using only
   numbers the tool returned: the headline per app, two or three moments that connect apps
   (busiest day, workout soundtrack, biggest binge, night-owl share), and how this year differs
   from last year if `compared_with_previous_year` is there. Mention `warnings`, especially a
   history that covers only part of the year.
5. **Follow-ups.** Use `top_items` with filters (month, `hour_from`/`hour_to`, weekday, text,
   date range), `activity_over_time` and `what_happened_on` instead of guessing.
6. **Report.** Offer `build_report`. Default `privacy: "share"` is safe to post. Only set
   `include_search_terms: true` after the user says yes, and only use `privacy: "full"` for a
   copy they keep to themselves. Give them the path and say the page switches between
   English and Chinese and saves a share card as PNG.

## Rules

- Never invent or round up numbers, and never fill gaps from general knowledge of an artist
  or show. If a tool didn't return it, say you don't have it.
- YouTube has no watch time in its exports: talk about videos, not hours.
- Steps take the larger device total per day (no double counting of iPhone + Watch).
- Don't bring up search terms, health figures or late-night habits in a playful way unless
  the user is clearly happy to; keep it kind.

## 中文说明

用户说“年度总结”“年度回顾”“我的 Wrapped”时使用。流程：问清导出文件位置（没有就调用
`export_guide`，`lang: "zh"`）和时区 → `scan_exports` 说明找到了什么、跳过了什么、有哪些
Netflix 个人资料 → `year_in_review` 用工具给出的数字讲几段故事，提到警告（例如只覆盖部分年份）
→ 追问时用 `top_items`、`activity_over_time`、`what_happened_on` → 提议 `build_report`，
默认 `share` 模式可公开分享；搜索词只有用户同意后才加入。不要编造或凑整数字；YouTube 没有观看时长，
只说视频个数。
