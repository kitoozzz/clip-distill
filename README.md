# Clip-Distill

极简 AI Agent 内容采集与知识提炼 Skill：把抖音、B站、微信公众号和网页链接，用最低成本变成干净的结构化 Markdown 笔记（默认存本地 / Obsidian，可选一键推送思源笔记）。

## 特点
- **极简无负担**：零前端、零数据库、零后台常驻进程，核心脚本控制在 500 行以内。
- **采集不造轮子**：B站用 `yt-dlp` 优先拉取自带/AI 字幕；抖音可选对接免费自托管 `Douyin_TikTok_Download_API`（自愈 Cookie + 本地免费 FunASR）；公众号/网页用 `trafilatura` / `wxfetch`。
- **先筛再转 + 评论联合蒸馏**：支持轻量预览过滤水视频，并结合高赞评论补齐纠错与争议。

## 快速开始
```bash
uv sync
cp .env.example .env
# 按需填入 ASR_API_KEY（以及可选的 DTK_API_URL / SIYUAN_TOKEN）
```

将本目录放入你所用 AI Agent 的 Skill 目录（或直接在本目录打开 Agent），发一句「帮我把这条链接提炼进笔记」即可。
