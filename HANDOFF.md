# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 新建独立项目骨架：`AGENTS.md`、`PROJECT.md`、`RULES.md`、`HANDOFF.md`、`SKILL.md`、`pyproject.toml`、`.env.example`、`README.md`、`.gitignore`、`templates/*.md`。
- 验证：目录与规范文件已初始化，无业务代码运行。

## 当前活跃约束与技术坑
- 旧仓库位于 `d:\AI_Workspace\知识库\knowledge-pipeline`，仅作只读参考（可参考 `src/siyuan/writer.py`、`src/sources/wechat_article.py` 细节），禁止直接修改旧仓库。
- 音频抽音必须单遍 16kHz 单声道 32kbps 切分（`ffmpeg -vn -ac 1 -ar 16000 -b:a 32k -f segment -segment_time 300`），转完即删临时音视频；首轮实测需人工核对低码率转录质量（术语/数字/否定词）。
- 抖音主路径对接 `Douyin_TikTok_Download_API`（`DTK_API_URL`），未配置时降级免 Docker 轻量路径。

## 挂起问题（无则留空）
-

## 下一步精确任务
- 目标：完成阶段 1 核心脚本 `scripts/fetch.py`（支持 B站 `yt-dlp` 字幕优先、公众号/网页抓取、`--preview` 轻量元信息、32kbps 并发 ASR 与本地 `.txt` 缓存）。
- 涉及文件：`scripts/fetch.py`、`pyproject.toml`。
- 完成标准：实测 1 条 B站链接（字幕模式 <=5s）、1 条公众号/网页链接、1 条本地长视频（并发 ASR 正常落盘且临时音频清理干净），退出码 0 后提交 Git。
