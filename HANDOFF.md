# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 更新 `PROJECT.md` 补齐运行时/开发阶段可并发流程；修复 `pyproject.toml`（改为 `[tool.uv] package = false` 解决 `uv sync` 构建报错）。
- 新增 `scripts/fetch.py`（306 行）与 `tests/test_fetch.py`：支持 B站字幕优先+热评并发、公众号/网页提取、`--preview` 多链接并发、32kbps 分段并发 ASR 与 `cache/` 本地 `.txt` 缓存。
- 实测：`uv sync` 成功；`uv run python tests/test_fetch.py` 全通过（含模拟并发 ASR 与临时目录清理）；实测网页 `--full`（5.58s, exit=0）、缓存命中、B站+网页并发 `--preview`（3.52s, exit=0, 含前 5 条高赞热评）。

## 当前活跃约束与技术坑
- 旧仓库位于 `d:\AI_Workspace\知识库\knowledge-pipeline`，仅作只读参考，禁止修改。
- 音频抽音固定单遍 16kHz 单声道 32kbps 300s 切分，转完即删临时目录；首轮真实 ASR 需人工核对术语/数字/否定词质量。
- 核心代码规模红线：`scripts/` 总计 <= 500 行（当前 `scripts/fetch.py` 306 行，剩余预算约 194 行给 `siyuan_push.py` 与 `batch.py`）。

## 挂起问题（无则留空）
- 本机 PATH 缺少 `ffmpeg`（可用 `winget install Gyan.FFmpeg` 安装）且项目根目录尚无 `.env`（缺 `ASR_API_KEY`），暂未完成真实本地长视频并发 ASR 与 B站登录态字幕（`YTDLP_COOKIES_FROM_BROWSER`）端到端验收。

## 下一步精确任务
- 目标：
  1. 补齐 `ffmpeg` 与 `.env`（填入 `ASR_API_KEY`，可选 `YTDLP_COOKIES_FROM_BROWSER`）后，完成阶段 1 真实 B站字幕 + 公众号 + 本地长视频并发 ASR 验收；
  2. 可并行启动阶段 2 独立模块 `scripts/siyuan_push.py`（按 `custom-source-key` 查重后推送思源，预算 <= 90 行）。
- 涉及文件：`scripts/fetch.py`（如需微调）、`scripts/siyuan_push.py`。
- 完成标准：三类真实目标全部退出码 0、临时音频清理干净、人工确认低码率转录质量，提交 Git。
