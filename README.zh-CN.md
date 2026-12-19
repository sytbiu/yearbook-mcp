# yearbook-mcp

[English](README.md) · **简体中文**

用你自己就能下载的数据导出做年度回顾：Spotify、YouTube 和 YouTube Music、Google 搜索、
Netflix、Apple 健康，合成一个完整的年度故事，全部在你自己的电脑上完成。可以作为 MCP
服务器给 AI 助手用（“三月份半夜我都在听什么？”），也可以直接用命令行，最后得到一页可以分享的
中英双语报告。

**[打开在线示例](https://sytbiu.github.io/yearbook-mcp/#zh)**：一份用虚构样例数据生成的完整报告。

![报告顶部，使用虚构的样例数据生成](docs/report-en.png)

## 为什么还要再做一个 “Wrapped”？

大多数年度回顾工具只读一个应用。可你的一年是在所有应用之间度过的，有意思的东西往往在它们之间：
停跑的那一周你开始追哪部剧，锻炼时你真正在听什么歌，某天晚上搜完火车票又连看了三个旅行视频。
yearbook-mcp 认真读取每一种导出格式，把所有记录换算到你自己的时区，并且让你（或你的 AI 助手）
跨应用提问。

- **只在本地运行。** 只读取磁盘上的文件，zip 直接读取不解压；报告页面不从网上加载任何东西
  （页面带有严格的内容安全策略）。
- **为真实导出而做。** 按文件内容识别，而不是按文件名，所以任何语言的 Takeout 文件夹都能用。
  同一份历史出现两次（JSON 和 HTML 各一份、Spotify 完整版和简版、两份 Apple 健康导出）会被识别出来，
  只算一次。
- **数字诚实。** 只覆盖部分年份的历史会标出来；与去年的对比只按相同日期、而且只比较两年都有完整
  记录的应用。见[统计方法](#统计方法)。
- **中英双语。** 一页同时包含中文和英文，顶部一键切换；分享卡片也有两种语言。

## 你会得到什么

- 每个应用的核心数字，以及把所有应用按周排在同一条时间轴上的“一年的节奏”。
- 逐月卡片：每个月最常听的艺人、最常看的频道和剧集，以及日均步数。
- 你的一天：每个应用在一天中的哪些时段占据了你。
- 榜单：艺人、歌曲、播客、频道、反复看的视频、剧集、锻炼。
- 跨应用的高光时刻：最忙碌的一天、最长连续天数、最疯狂的一次追剧、单曲循环、你的运动歌单
  （Apple 健康锻炼期间播放的 Spotify 音乐）、今年新发现的艺人、夜猫子指数、今年的第一首歌。
- 历史记录足够长时，与上一年的对比。
- 一张 1080 × 1350 的分享卡片，可以在页面里直接存成 PNG。

![中英文分享卡片](docs/share-cards.png)

## 支持的导出

| 应用 | 文件 | 获取方式 |
| --- | --- | --- |
| Spotify | `Streaming_History_Audio_*.json`（扩展版，完整历史），或 `StreamingHistory_music_*.json` / `StreamingHistory_podcast_*.json`（账户数据，最近一年） | spotify.com/account/privacy → 下载你的数据。Spotify 说扩展版最长可能要 30 天。 |
| YouTube、YouTube Music | Takeout 的 `watch-history.json` / `search-history.json`，或对应的 `.html` | takeout.google.com → YouTube 和 YouTube Music（历史记录，建议选 JSON） |
| Google 搜索 | Takeout 的 `My Activity/Search/MyActivity.json`（或 `.html`） | takeout.google.com → 我的活动 |
| Netflix | `NetflixViewingHistory.csv`（只有日期），或完整数据下载中的 `ViewingActivity.csv`（有时间和时长） | 账户 → 观看记录 → 全部下载；或 netflix.com/account/getmyinfo |
| Apple 健康 | `export.zip` / `export.xml`（读取步数和锻炼） | “健康”App → 头像 → 导出所有健康数据 |

`yearbook guide --lang zh`（或 `export_guide` 工具）会用中文列出这些步骤。

## 给 AI 助手用（MCP）

这个包还没有发布到 PyPI，可以用 [uv](https://docs.astral.sh/uv/) 直接从 GitHub 安装。

**Claude Code**

```bash
claude mcp add yearbook -- uvx --from git+https://github.com/sytbiu/yearbook-mcp yearbook-mcp
```

**Claude Desktop** 以及其他 MCP 客户端（`claude_desktop_config.json`）：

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

然后就可以问，比如：*“我的导出文件在 ~/Downloads/exports，帮我看看我的 2026 年，我在 Asia/Shanghai 时区。”*
[`skill/yearbook/SKILL.md`](skill/yearbook/SKILL.md) 为支持 skill 的助手写好了一套对话流程。

| 工具 | 作用 |
| --- | --- |
| `scan_exports` | 在文件夹和 zip 里查找导出文件，列出每个文件的内容、哪些年份有数据、哪些文件被跳过以及原因。 |
| `year_in_review` | 以结构化数据返回完整的年度总结。 |
| `top_items` | 艺人、歌曲、专辑、播客、频道、视频、剧集、搜索或锻炼的排行，可按月份、时段（22 到 3 表示跨过午夜）、星期、文字或日期范围筛选。 |
| `activity_over_time` | 单个应用按天、周、月、星期或小时的变化。 |
| `what_happened_on` | 某一天在所有应用里发生的一切，按时间排列。 |
| `build_report` | 生成 HTML 报告页。 |
| `export_guide` | 各平台导出数据的申请步骤。 |

## 命令行用法

```bash
# 用虚构的样例数据试一试：
uvx --from git+https://github.com/sytbiu/yearbook-mcp yearbook demo --open --lang zh

# 用你自己的导出（文件夹、zip 或单个文件，可以给多个）：
yearbook scan ~/Downloads/exports
yearbook report ~/Downloads/exports --tz Asia/Shanghai --lang zh --open
yearbook summary ~/Downloads/exports --year 2026 --tz Asia/Shanghai
```

## 隐私

这个工具不会上传任何东西。如果你通过 AI 助手使用，工具返回的数字和标题会像你和助手分享的其他内容一样
发送给那个助手。

报告有两种模式。`share`（默认）不包含设备名称（比如“Alex's iPhone”）、Netflix 个人资料名和文件名，
可以放心公开分享；`full` 会包含它们。搜索词属于个人隐私，只有你明确要求时才会出现
（`include_search_terms` / `--search-terms`）。Spotify 私密会话的播放和 YouTube 广告一律不计入。

## 统计方法

- 日期和小时都按你的时区计算（你传入的时区，或电脑的时区）。一次播放或一个视频归属于它开始的时刻。
- **Spotify 播放次数**只计入至少 30 秒的播放；更短的播放仍然计入分钟数。艺人按分钟数排名，歌曲按播放次数排名。
- **YouTube** 导出数据没有观看时长，所以按视频个数统计。已删除或私享的视频算作看过，但没有标题。
  **YouTube Music** 按播放的歌曲数统计。
- **Netflix 观看**指至少一分钟的一条记录（预告片和预览不计入）。小时数来自完整数据下载；简版 CSV 只有日期。
  剧名从 `剧名: Season 2: 集名` 这样的标题中拆出。如果账号有几个人共用，请传入 `netflix_profile`。
- **步数**：iPhone 和 Apple Watch 会同时记录同一段步行，所以每天的步数取各设备中较大的那个，而不是相加。
  在一天中切换设备的日子里，这个数字可能比“健康”App 自己的数字略低。
- **今年新发现**的艺人：只有当 Spotify 历史记录至少早于这一年半年时才会统计。
- **与去年相比**：两年都按相同日期统计（1 月 1 日到今年最后一天有数据的日期），并且跳过两年记录覆盖不完整的应用。

### 已知限制

- Takeout HTML 中的日期支持英文和中文格式；其他语言请改为导出 JSON（扫描结果会告诉你有多少条无法读取）。
  HTML 中含义不明确的时区缩写（例如 CST）按你自己的当地时间理解。
- Netflix 简版 CSV 的日期格式随账户地区而变。工具会根据文件“最新在前”的顺序推断日和月的顺序，无法判断时会提示。
- Apple 健康：只读取步数和锻炼，睡眠、心率等其他数据会被忽略。

## 开发

```bash
uv sync
uv run pytest
uv run yearbook demo --open
# 重新生成在线示例页：
uv run yearbook demo -o docs/index.html
```

测试覆盖每种格式的手写样例，以及 `yearbook_mcp/samples.py` 生成的一整套逼真但完全虚构的导出数据
（截图用的就是这套数据）。

## 关于这个项目

由 [sytbiu](https://github.com/sytbiu) 在 AI 编程助手（Claude）的帮助下完成。发布前每一部分都经过审阅和测试；
每个解析器开头的说明都写明了它读取的导出格式。

## 许可证

MIT。Spotify、YouTube、Google、Netflix 和 Apple 健康是各自所有者的商标；本项目与它们没有任何关联，也未获得其认可。
