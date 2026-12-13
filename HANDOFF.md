# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 修复 `scripts/douyin.py`（78 行）适配 DTK v5 真实接口路径 `/api/v1/douyin/video` 与归一化字段（递归提取 `media`/`video`/`audio` URL，补齐 `caption`、`author.display_name`、嵌套 `duration`），并隔离 `test_douyin.py` 不受本地 `.env` 干扰。
- 核心代码总量：`scripts/` 共 4 个文件合计 **494 行**（<= 500 行红线）。
- 全量自检通过：`test_fetch`、`test_siyuan_push`、`test_douyin`、`test_batch` 与 500 行核验 5/5 PASS。

## 当前活跃约束与技术坑
- 旧仓库位于 `d:\AI_Workspace\知识库\knowledge-pipeline`，仅作只读参考，禁止修改。
- `fetch.py` 延迟导入 `douyin` 避免与 `douyin.py` 顶部导入 `read_cache`/`write_cache` 形成循环依赖，勿随意挪回顶部。
- 音频抽音固定单遍 16kHz 单声道 32kbps 300s 切分，转完即删临时目录；首轮真实 ASR 需人工核对术语/数字/否定词质量。

## 挂起问题（无则留空）
- 本机环境（`ffmpeg`、`.env`、DTK v5）已齐备，待实测一条真实抖音链接确认 v5 音频下载 + ASR 全链路跑通。

## 下一步精确任务
- 目标：补齐本机 `ffmpeg` 与 `.env` 后，执行真实端到端日用验收（B站字幕、公众号/网页、抖音、本地长视频并发 ASR、批量提炼与可选思源推送）。
- 涉及文件：`.env`（本地不入库），如实测发现边界问题再定点微调对应 `scripts/*.py`。
- 完成标准：各类真实链接退出码 0、防重生效、临时音频清理干净，连续 7 天个人日用无卡点。
