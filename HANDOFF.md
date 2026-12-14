# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 完成开源 1.0 路线 M3 阶段（3 路并发 + 终审联调）并合并至 `master`：
  - 新增 `src/clip_distill/batch.py`（`state.jsonl` 分步断点续跑、`--retry-failed`、按平台独立限流熔断、`write_batch_report`）并接入 `cli.py`（默认免费，需 `--allow-paid` 才放行付费）。
  - 终审修复 `cli.py` 与 `batch.py` 之间 3 处集成错位（`targets/output_dir/template_name/on_overflow` 关键字对齐、`counts.done` 计数读取、`paused_platforms` 熔断字段）。
  - 补齐开源门面：`docs/siyuan-api-notes.md`、`examples/sample_article.md`、`examples/sample_video_audio_only.md`、`LICENSE`（MIT）、`CONTRIBUTING.md`、更新 `README.md` 与 `SKILL.md`；`.gitignore` 新增 `cookies.txt`。
- 实测：`uv run ruff check src tests` 0 错误；`uv run pytest -q` 107 passed；真实端到端 `clip-distill batch` + `--retry-failed` 验证通过。

## 当前活跃约束与技术坑
- `scripts/` 历史过渡脚本暂保留，若准备发布公开 v1.0.0 可统一评估删除（同时清理旧 `tests/test_{batch,douyin,fetch,siyuan_push}.py`）。
- 1.0 五条底线已全部落地并受单测保护；`README.md` 顶部 CI 徽章 `OWNER/REPO` 待绑定 GitHub 仓库后替换。

## 挂起问题（无则留空）
- 尚未绑定 GitHub `origin` 远程地址。

## 下一步精确任务
- 目标：推送至 GitHub 仓库 → 替换 `README.md` CI 徽章为实际仓库名 → 找 2~3 位朋友或在干净环境跑一遍 5 分钟盲测 → 打 `v1.0.0` Tag 发布。
- 台式机衔接：拉取仓库后运行 `uv sync --all-groups`、`uv run clip-distill doctor` 与 `uv run pytest -q`，按需复制本地 `.env`（不入库）。
