---
name: clip-distill
description: 极简内容采集与知识提炼技能。当用户发来抖音、B站、微信公众号或网页链接，要求提炼成知识笔记、保存到本地 Markdown/Obsidian 或推送到思源笔记时激活。
---

# Clip-Distill 使用规范

## 核心工作流

1. **多链接先筛再转**
   - 当用户一次提供 >= 3 条链接或收藏列表时，先运行 `uv run python scripts/fetch.py --preview <urls...>`，只拉取标题、时长和简介。
   - 快速列出每条的价值判断与推荐采集清单，经用户确认后再对选中链接执行 `--full`，避免浪费转录时间。

2. **获取干净原文**
   - 单条或确认后的链接运行 `uv run python scripts/fetch.py --full <url>`，获取统一 JSON（含 `source_key`、`title`、`author`、`url`、`text`）。
   - 若命中本地原文缓存，直接复用，不重复消耗 ASR 费用。

3. **按场景提炼笔记（单条由当前 Agent 直接完成）**
   - 根据内容类型选择对应模板（位于 `templates/`）：
     - 实操教程/工具使用：`templates/tutorial.md`
     - 商业/投资/观点拆解：`templates/analysis.md`
     - 深度长文/论文精读：`templates/article.md`
   - 输出标准 Markdown，顶部必须包含 YAML Frontmatter（`title`, `source_key`, `source_url`, `author`, `platform`, `tags`, `captured_at`），末尾用 `<details>` 折叠原始转录或原文摘录。
   - **原始转录必须先润色再折叠**（用户 2026-12-14 明确要求）：按上下文改掉 ASR 错字、删掉识别残留（emoji、乱码、语气词堆叠、无意义重复）、按语义分段（一个话题一段）。但只做"让它读得舒服"，**不改观点、不补事实、不删有信息量的句子**，保留第一人称口语口气；拿不准的专有名词留原词并写进文末「转录备注」。summary 标 `（已润色：修正识别错字并分段，原意未改）`。
   - 批量链接（>= 5 条且用户希望后台直接跑完）改调 `uv run python scripts/batch.py <urls_file>`。

4. **自由落库与防重（正式落点 = 思源知识库）**
   - 先把 `.md` 保存到 `.env` 中 `OUTPUT_DIR`（中转 + 防丢备份），保存前检查目录内是否已存在相同 `source_key`。
   - 再运行 `uv run python scripts/siyuan_push.py <md_path> --dir "<分类目录>"` 推入思源知识库，按内容归类：
     - 技术/AI/编程/工具 → `AI与项目开发`（偏方法论子话题可用 `AI与项目开发/软件开发方法`）或 `AI与编程`
     - 学习方法、认知、思维方式 → `学习与知识管理`
     - 行业观察、时事、趣闻 → `兴趣与见闻`
     - 健身/健康/穿搭 → `健康与穿搭`
     - 求职、职业规划、职场 → `工作与求职`
     - 情绪、人际、人生选择 → `生活与关系`
     - 个人复盘、自我总结 → `个人沉淀`
     - 拿不准或跨类 → `01 待分类`（严禁自己新建目录）
   - 同一条链接不要在几秒内连推两次：思源 SQL 索引有延迟，会重复建文。
   - **判断"这条是否已收录"要按标题模糊比对知识库全部文档**（双向包含/最长公共子串），不能只看 `custom-source-key` 属性——历史上手动存过的笔记没有这个标记。
   - 批量入库用 `batch.py <urls_file> --dir "<分类目录>" --template analysis`。
   - **B 站**：Chrome 运行时 yt-dlp 读不到 cookie（`Could not copy Chrome cookie database`）。替代路径：Chrome Relay 页面上下文取 `nav`→`mid`、`/x/v3/fav/folder/created/list-all`、`/x/v3/fav/resource/list`、`/x/player/playurl?fnval=16` 的 `dash.audio[0].baseUrl`（有时效，取完立刻下载），下载带 `Referer: https://www.bilibili.com/`，再调 `fetch.transcribe_media` 转写。
   - **图文作品**（URL 跳 `/note/`，DTK 无媒体、yt-dlp 也解析不了）不要跳过：在已登录抖音页面的上下文里 `fetch('/aweme/v1/web/aweme/detail/?device_platform=webapp&aid=6383&aweme_id=<id>', {credentials:'include'})` 可取 `aweme_detail.desc`（长文案，平台会截断）+ `images[].url_list`（原图，下载带 Referer）；图内文字由我读图归纳，并核对配图是否与正文一致。
   - 提炼失败时仍保留原文并存为「待整理」笔记（推 `01 待分类`），绝不让采集白跑。
