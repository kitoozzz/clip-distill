# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 完成开源 1.0 路线 M2 阶段（3 路并发开发 + 审查联调）：
  - `cache.py` 新增 `.meta.json` 元信息缓存，`web.py` 命中缓存保留标题/作者；`base.py` 新增 `transcribe_media_with_meta`，`bilibili/douyin/local` 真实调用 ASR 时准确回填 `paid_service_used`。
  - 新增 `src/clip_distill/distill.py`：`estimate_targets`（4 桶零联网预估，支持网页/B站/抖音/本地缓存命中识别）、`distill_markdown`（禁止静默截断，支持 `error / save-raw / chunk`，重跑自动从 `<details>` 解包原文并保住覆盖说明）。
  - `sinks/markdown.py` 新增 `validate_note`；`sinks/siyuan.py` 新增进程内 `_SESSION_PUSHED_KEYS` 防 SQL 索引延迟重复建文；`cli.py` 新增 `estimate` 与 `distill` 子命令。
- 实测：`uv run ruff check src tests` 0 错误；`uv run pytest -q` 96 passed；`clip-distill estimate` JSON/人类模式均通过实测。

## 当前活跃约束与技术坑
- `scripts/` 暂保留作过渡兼容，待 M3 `src/clip_distill/batch.py` 验收完成后可统一评估清理。
- 1.0 五条底线已全部具备工程落点，M3 重点守住「失败不毁已有成果 + 按平台独立限流熔断」。

## 挂起问题（无则留空）
- 无。

## 下一步精确任务
- 目标：执行 M3（3 路并发：M3-A `src/clip_distill/batch.py` 分步断点续跑与按平台熔断 / M3-B `cli.py` 接入 `batch` / M3-C `docs/siyuan-api-notes.md`、`examples/`、`LICENSE`、`CONTRIBUTING.md` 与 `README.md`/`SKILL.md` 收口）。
- 完成标准：模拟 20 条混合目标中断 + 单平台限流熔断后 `--retry-failed` 精准续跑；全量 `ruff` + `pytest` 100% 绿灯，达到开源 1.0 发布条件。
