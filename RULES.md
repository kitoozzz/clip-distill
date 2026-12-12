# 项目技术边界与 AI 协作铁律

## 技术栈红黑榜
- 必须用：Python 3.11+、`uv`、`httpx`（异步并发）、`ffmpeg`、成熟开源采集器（`yt-dlp` / `trafilatura` / `wxfetch` / 可选 `Douyin_TikTok_Download_API`）、标准 Markdown + YAML Frontmatter。
- 绝对不用：自研 Web 前端、本地 SQLite 双状态库、手写 JSON 文件锁队列、常驻后台守护进程、自研抖音反爬爬虫、独立笔记编辑器与 Word 导出器。

## 代码与目录红线
- 核心目录与职责：
  - `SKILL.md`：Agent 调度规范、先筛再转规则、提炼模板与落库约定。
  - `scripts/fetch.py`：统一链接解析、字幕优先、32kbps 16kHz 单声道并发 ASR 与临时文件自动清理。
  - `scripts/batch.py`：多链接 `asyncio` 并发调用便宜 LLM API 提炼与落库。
  - `scripts/siyuan_push.py`：可选插件，按 `custom-source-key` 查重后写入思源。
  - `templates/`：3 套外置提炼模板（教程 / 观点拆解 / 深度长文）。
- 代码规模上限：核心业务代码（`scripts/`）<= 500 行，超限必须先删再加。
- 去重唯一原则：以目标位置为单一事实来源（本地目录查 `source_key`，思源查 `custom-source-key`）。

## 执行铁律（6 条）
1. 价值先行：动手前先用 1 句话说明本任务对用户的实际价值，说不清不干。
2. 任务块交付：一次只做 1 个可独立验证的小块，验证通过立即提交 Git。
3. 定义完成即收口：达到预定验收标准立刻停手，严禁顺手重构或自行加需求。
4. 卡住挂起并记录：同一问题尝试 2 轮未解决立刻停下，把现象与已排除方向写进 `HANDOFF.md`，不死磕烧 Token。
5. 严禁新建过程文档：不写工单、不写复盘长文、不建历史归档文件夹，全部历史交给 Git。
6. 同步覆盖更新：每个任务块收工前，必须同步覆盖更新 `PROJECT.md`（人话进度区）和 `HANDOFF.md`（技术交接区）；代码与实测结果永远高于文档。
