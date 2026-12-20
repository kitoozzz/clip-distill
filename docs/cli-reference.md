# Clip-Distill 命令行与进阶用法

本文档面向希望直接使用 CLI、了解命令参数或排查进阶配置的用户与开发者；日常使用推荐直接通过 AI Agent 以自然语言驱动（见 [`../README.md`](../README.md) 与 [`../SKILL.md`](../SKILL.md)）。

## 三档使用方式

| 档位 | 命令 | 需要密钥 | 得到什么 |
| --- | --- | --- | --- |
| 免费基础采集 | `clip-distill fetch <url> --free --save` | 不需要 | 干净原文，存成本地 Markdown |
| 配合已有 AI | `clip-distill fetch <url> --free --prompt` | 不需要 | 干净原文 + 提炼指令，可粘到网页版 ChatGPT / Claude |
| 全自动转录与推送 | `clip-distill fetch <url> --save` + `clip-distill push <md> --dir "<目录>"` | 本机免费 ASR 免 Key；云端 ASR / 思源按需 | 转录好的原文直接落库；要结构化提炼再配 LLM 或走批量模式 |

`--free` 的含义是：不调用任何云端收费转录和大模型，不花一分钱。网页、公众号正文、带字幕视频以及本机免费语音识别（`ASR_API_BASE` 指向 `127.0.0.1` / `localhost`）均可免费运行。

## 手动安装与体检

### 1. 安装

推荐用 [uv](https://docs.astral.sh/uv/)：

```powershell
# Windows PowerShell
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

从源码运行：

```bash
git clone https://github.com/kitoozzz/clip-distill.git
cd clip-distill
uv sync
uv run clip-distill --help
```

Windows 下如果 `uv sync` 遇到 TLS 断连（如 `unexpected-eof`），改用 `uv sync --system-certs` 重试，仍失败见 [`install_failed`](TROUBLESHOOTING.md#install_failed)。

也可以直接用 `uv tool` 从 GitHub 全局安装：

```bash
uv tool install git+https://github.com/kitoozzz/clip-distill.git
```

源码方式下，把后文的 `clip-distill` 换成 `uv run clip-distill` 即可。

### 2. 环境体检

```bash
clip-distill doctor
clip-distill doctor --json
```

分三档检查环境：基础免费采集、媒体采集与本地语音（含本机 ASR 探活与抖音 DTK）、付费自动化与思源。`--json` 输出机器可读报告，`ok` 为 `true` 表示基础免费可用，`checks` 每条带 `fix_hint`。

### 3. 抓第一篇文章与预览

```bash
clip-distill fetch https://example.com/some-article --free --save
clip-distill fetch <url> --preview
```

默认保存到 `./notes`，兼容 Obsidian。`--preview` 只返回标题、时长、简介或正文开头，不下载音频、不做转录。

### 4. 可选：推送到思源笔记

在工作区外 `~/.config/clip-distill/.env` 填写 `SIYUAN_API_URL`、`SIYUAN_TOKEN`、`SIYUAN_NOTEBOOK_ID` 后：

```bash
clip-distill push ./notes/<文件名>.md --dir "01 待分类"
```

按 `source_key` 去重，重复推送不会建出第二篇文档。

## 命令一览

| 命令 | 用途 |
| --- | --- |
| `clip-distill doctor [--json]` | 环境体检，分成基础免费 / 媒体采集 / 付费自动化三档 |
| `clip-distill fetch <urls...> [--preview] [--free] [--save] [--out DIR] [--prompt] [--template ...] [--json]` | 采集一个或多个目标 |
| `clip-distill douyin-favorites [collections\|bookmarks\|collection] [--id ID] [--identity ID] [--params JSON] [--json]` | 通过 DTK v5 原生接口读取抖音收藏夹与收藏视频 |
| `clip-distill estimate <urls...> [--json]` | 先算账再动手：判重、抓取与转录的费用预览 |
| `clip-distill distill <md_path> [--overflow error\|save-raw\|chunk] [--free] [--template ...] [--json]` | 对已落盘的原文重新提炼，不再抓取和转录 |
| `clip-distill batch <urls_file> [--allow-paid] [--distill] [--retry-failed] [--out DIR] [--state FILE] [--report FILE] [--template ...] [--overflow ...] [--push-dir SUBDIR] [--concurrency N] [--json]` | 批量跑清单，断点续跑与按平台熔断 |
| `clip-distill push <md_path> [--dir SUBDIR] [--json]` | 把本地 Markdown 推到思源 |

### 先算账再动手：`estimate`

```bash
clip-distill estimate https://example.com/a https://www.bilibili.com/video/BV1xx411c7mD
```

不联网、不花钱，按链接形态和本地缓存将目标分为 `cached_free`、`free_direct`、`may_need_paid`、`unknown` 四档，并区分本机免费语音识别与云端付费转录。

### 单篇重试：`distill`

```bash
clip-distill distill ./notes/某篇文章.md --overflow error      # 默认：超长直接报错
clip-distill distill ./notes/某篇文章.md --overflow save-raw   # 保留原文并标记待整理
clip-distill distill ./notes/某篇文章.md --overflow chunk      # 分段提炼后合并
```

只读已落盘 Markdown，不重新抓取、不重新转录；原文超过单次上限（24000 字）绝不悄悄截断。

### 批量跑清单：`batch`

```bash
clip-distill batch urls.txt                           # 默认免费采集，不扣费
clip-distill batch urls.txt --distill --allow-paid     # 采集后接着提炼
clip-distill batch urls.txt --retry-failed             # 只补跑上次失败或暂停的条目
```

- 默认免费安全，不加 `--allow-paid` 不调用云端付费 ASR / LLM。
- 进度写入 `<输出目录>/.batch_state.jsonl`，支持断点续跑。
- 按平台独立熔断：同一平台连续 3 条撞风控只暂停该平台，不影响其余平台。

### 抖音收藏夹：`douyin-favorites`

```bash
clip-distill douyin-favorites collections --identity <身份ID> --json
clip-distill douyin-favorites bookmarks --identity <身份ID> --json
clip-distill douyin-favorites collection --id <收藏夹ID> --identity <身份ID> --json
```

复用 `~/.config/clip-distill/.env` 中的 `DTK_API_URL` 与 `DTK_API_KEY`（Key 需同时具备 `douyin:read` 和 `identity:manage` 权限），支持 `DTK_IDENTITY_ID` 作为 `--identity` 的默认值；默认带 `wait=30` 并按 `wait + 15s` 动态调整超时（需更长等待可传 `--params '{"wait": 60}'`），本机地址自动绕过代理，零浏览器爬虫依赖。详细搭建见 [`dtk-setup.md`](dtk-setup.md)。

## 接 Agent 后的提炼成本策略

- 单篇且当前 Agent 模型便宜、上下文吃得下：直接按 `templates/*.md` 读原文提炼，免配 `LLM_API_KEY`。
- 一次多篇、超长正文或批量无人值守：按需配置便宜的外部 LLM（`LLM_API_BASE` + `LLM_API_KEY` + `LLM_MODEL`），走 `distill` 或 `batch --distill --allow-paid`。
- 不想配任何 LLM：用 `--prompt` 导出干净原文和提炼指令，粘贴给网页版 AI。

## 按你的习惯定制

- 提炼模板：直接编辑 `templates/tutorial.md`、`templates/analysis.md`、`templates/article.md`。
- 保存目录（对接 Obsidian）：在 `~/.config/clip-distill/.env` 设置 `OUTPUT_DIR=<你的 Vault 目录>`，或运行时传 `--out`。

## 升级与彻底卸载

- 升级：进入项目目录执行 `git pull`，再执行 `uv sync`（Windows 遇 TLS 断连加 `--system-certs`）。
- 卸载：删除项目文件夹和 `~/.config/clip-distill/.env`（先备份 `notes/`）；如搭了抖音 DTK，在 DTK 目录执行 `docker compose -p dtk -f docker/compose.yml down -v`。

## 数据去向与隐私

- 留在本地：网页与公众号正文抓取、字幕下载、本机免费语音识别、Markdown 写入与 `source_key` 去重。
- 发往你配置的外部服务：云端语音转录（ASR）、外部批量提炼（LLM）、思源推送。
- 本项目无中转服务器、无账号体系、无遥测数据。
- 密钥与 Cookie 仅存本机 `~/.config/clip-distill/.env` 或临时终端变量，绝不粘贴进聊天框、绝不提交 Git；Windows 上 `YTDLP_COOKIES_FROM_BROWSER` 保持留空，改用导出的 `cookies.txt`。

## 相关文档

- [`../SKILL.md`](../SKILL.md)：Agent 调度规范与自然语言安装流程
- [`dtk-setup.md`](dtk-setup.md)：抖音 DTK v5 搭建、Cookie/UA、收藏夹与重启恢复
- [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md)：完整错误码与 3 步排障手册
- [`siyuan-api-notes.md`](siyuan-api-notes.md)：思源 API 实测踩坑指南
- [`../CONTRIBUTING.md`](../CONTRIBUTING.md)：参与开发与自检项
- [`../LICENSE`](../LICENSE)：MIT
