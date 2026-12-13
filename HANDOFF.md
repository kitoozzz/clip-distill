# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 移除全部热评/评论逻辑与文档；`scripts/fetch.py` 缩减至 ~280 行，进一步留出 500 行红线空间。
- 在 `PROJECT.md` 明确 3 个零冲突并行开发模块（A 思源防重推送 / B 抖音采集引擎 / C 批量并发提炼），便于并发开发。
- 实测：`uv run python tests/test_fetch.py` 全通过。

## 当前活跃约束与技术坑
- 旧仓库位于 `d:\AI_Workspace\知识库\knowledge-pipeline`，仅作只读参考（可参考 `src/siyuan/writer.py`），禁止修改。
- 音频抽音固定单遍 16kHz 单声道 32kbps 300s 切分，转完即删临时目录；首轮真实 ASR 需人工核对质量。
- 核心代码规模红线：`scripts/` 总计 <= 500 行（`fetch.py` 约 280 行，剩余约 220 行分配：模块 A `siyuan_push.py` <= 70 行、模块 B `douyin.py` <= 65 行、模块 C `batch.py` <= 85 行）。

## 挂起问题（无则留空）
- 本机 PATH 缺少 `ffmpeg` 且无 `.env`（缺 `ASR_API_KEY`），暂未做真实本地视频 ASR 验收。

## 下一步精确任务
- 目标：并行推进 3 个无冲突模块（各自只写对应脚本与测试）：
  - 模块 A：`scripts/siyuan_push.py` + `tests/test_siyuan_push.py`（读 Frontmatter `source_key`，查重 `custom-source-key` 后写入思源）。
  - 模块 B：`scripts/douyin.py` + `tests/test_douyin.py`（对接 `DTK_API_URL` 及轻量降级，返回与 `fetch.py` 相同的标准 dict）。
  - 模块 C：`scripts/batch.py` + `tests/test_batch.py`（读链接文件，并发调 `fetch_one` → DeepSeek/OpenAI 兼容 LLM 提炼 → 写本地 Markdown，按需调 `siyuan_push`）。
- 完成标准：各模块自测通过、总行数 `scripts/` <= 500 行、联调后提交 Git。
