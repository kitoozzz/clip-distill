---
name: clip-distill
description: 极简内容采集与知识提炼技能。当用户发来抖音、B站、微信公众号或网页链接，要求提炼成知识笔记、保存到本地 Markdown/Obsidian 或推送到思源笔记时激活。
---

# Clip-Distill 使用规范

## 核心工作流

1. **多链接先筛再转**
   - 当用户一次提供 >= 3 条链接或收藏列表时，先运行 `python scripts/fetch.py --preview <urls...>`，只拉取标题、时长、简介和前 5 条高赞评论。
   - 快速列出每条的价值判断与推荐采集清单，经用户确认后再对选中链接执行 `--full`，避免浪费转录时间。

2. **获取干净原文**
   - 单条或确认后的链接运行 `python scripts/fetch.py --full <url>`，获取统一 JSON（含 `source_key`、`title`、`author`、`url`、`text`、`top_comments`）。
   - 若命中本地原文缓存，直接复用，不重复消耗 ASR 费用。

3. **按场景提炼笔记（单条由当前 Agent 直接完成）**
   - 根据内容类型选择对应模板（位于 `templates/`）：
     - 实操教程/工具使用：`templates/tutorial.md`
     - 商业/投资/观点拆解：`templates/analysis.md`
     - 深度长文/论文精读：`templates/article.md`
   - 若 `top_comments` 含有效纠错或实操补充，在文末增加「社区补充与争议」小节；无实质内容则省略。
   - 输出标准 Markdown，顶部必须包含 YAML Frontmatter（`title`, `source_key`, `source_url`, `author`, `platform`, `tags`, `captured_at`），末尾用 `<details>` 折叠原始转录或原文摘录。
   - 批量链接（>= 5 条且用户希望后台直接跑完）改调 `python scripts/batch.py <urls_file>`。

4. **自由落库与防重**
   - 默认直接保存 `.md` 文件到 `.env` 中 `OUTPUT_DIR`（天然兼容本地目录与 Obsidian），保存前检查目录内是否已存在相同 `source_key`。
   - 若 `.env` 中配置了 `SIYUAN_TOKEN` 且用户未要求仅存本地，再运行 `python scripts/siyuan_push.py <md_path>` 查重并推送至思源笔记。
   - 提炼失败时仍保留原文并存为「待整理」笔记，绝不让采集白跑。
