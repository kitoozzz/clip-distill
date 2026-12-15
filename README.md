# Clip-Distill

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
<!-- CI 徽章：把 OWNER/REPO 换成实际仓库地址后即生效 -->
![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)

把公开网页、公众号文章和带字幕视频，变成干净的 Markdown 笔记。默认存本地，Obsidian 直接可用；思源笔记是可选推送插件。

零配置就能抓公开内容；需要转录、自动提炼或推送时，再按需配置自己的密钥。

- 成品样例：[`examples/sample_article.md`](examples/sample_article.md)（网页长文，零密钥）· [`examples/sample_video_audio_only.md`](examples/sample_video_audio_only.md)（带字幕视频，`coverage: audio_only`）
- 踩坑记录：[`docs/siyuan-api-notes.md`](docs/siyuan-api-notes.md)（思源 API 实测 5 个坑）
- 参与开发：[`CONTRIBUTING.md`](CONTRIBUTING.md)（环境、自检、Issue 模板）

## 在 AI Agent 中一句话安装

把本目录放进本地 Agent 的技能目录（或在项目里直接打开），然后复制下面这句话发给 Cursor / Claude Code / Codex / Antigravity / WorkBuddy 等本地 Agent：

> 帮我安装并初始化 Clip-Distill：先检查 `uv` 和 Python 3.11+，缺了就装；在项目目录执行 `uv sync`，Windows 下如果 TLS 断连（如 `unexpected-eof`）就改用 `uv sync --system-certs` 或国内镜像重试；装完运行 `clip-distill doctor --json`，再用这条公开网页 <url> 帮我生成第一篇笔记（`--free --save`）。需要密钥时先别向我要，先告诉我为什么需要、去哪拿、要不要花钱。

更短的一句版：

> 帮我装好 Clip-Distill 并抓第一篇网页笔记：先查 `uv` 和 Python 3.11+，`uv sync` 遇 Windows TLS 断连自动切 `--system-certs` 或国内镜像，装完跑 `clip-distill doctor --json`，再拿我给的公开网页跑 `clip-distill fetch <url> --free --save`。

Agent 会按 [`SKILL.md`](SKILL.md) 的「首次自然语言安装与初始化流程」执行；抓网页、公众号和带字幕视频全程免费，不会提前索要任何密钥。源码方式下命令前可加 `uv run`。安装细节与 TLS 兜底见 [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md#install_failed)。

## 三档使用方式

| 档位 | 命令 | 需要密钥 | 得到什么 |
| --- | --- | --- | --- |
| 免费基础采集 | `clip-distill fetch <url> --free --save` | 不需要 | 干净原文，存成本地 Markdown |
| 配合已有 AI | `clip-distill fetch <url> --free --prompt` | 不需要 | 干净原文 + 提炼指令，自己粘到网页版 ChatGPT / Claude |
| 全自动转录与推送 | `clip-distill fetch <url> --save` + `clip-distill push <md> --dir "<目录>"` | ASR / 思源必填，LLM 按需 | 转录好的原文直接落库；要结构化提炼再配 LLM 或走批量模式 |

`--free` 的含义是：不调用任何云端转录和大模型，不花一分钱。网页、公众号正文、带字幕的视频都属于这一档。

## 5 分钟零密钥上手

### 1. 安装

推荐用 [uv](https://docs.astral.sh/uv/)：

```bash
# Windows
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"

# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

当前从源码跑：

```bash
git clone <仓库地址> && cd clip-distill
uv sync
uv run clip-distill --help
```

Windows 下如果 `uv sync` 遇到 TLS 断连（如 `unexpected-eof`），改用 `uv sync --system-certs` 重试，仍失败再换国内镜像，详见 [`install_failed`](docs/TROUBLESHOOTING.md#install_failed)。

发布到 PyPI 后可以直接装：

```bash
uv tool install clip-distill
```

源码方式下，把后文的 `clip-distill` 换成 `uv run clip-distill` 即可。

### 2. 体检

```bash
clip-distill doctor
```

它会分三档列出环境：基础免费采集、Cookie 与音视频、付费自动化与思源。只想抓网页和带字幕视频的话，只要看到「基础免费采集可用」就够，`ffmpeg` 和各项密钥都显示缺失也不影响。

加 `--json` 可拿到机器可读报告：`ok` 为 `true` 表示基础免费可用，`ready_modes` 是当前能用的能力清单，`checks` 里每条都带 `fix_hint`。

### 3. 抓第一篇文章

找一篇公开的公众号文章或博客，执行：

```bash
clip-distill fetch https://example.com/some-article --free --save
```

成功后会打印保存路径（默认在 `./notes`），用 Obsidian 打开这个目录，或者直接用任何 Markdown 编辑器看，就已经是一篇带来源信息的笔记了。

想先看看这条内容值不值得抓：

```bash
clip-distill fetch <url> --preview
```

只返回标题、时长、简介或正文开头，不下载音频、不做转录。预览结果的 `coverage` 是 `partial`、`partial` 为 `true`，别拿它当全文。

### 4. 可选：接入思源

在 `.env` 里填 `SIYUAN_API_URL`、`SIYUAN_TOKEN`、`SIYUAN_NOTEBOOK_ID` 后：

```bash
clip-distill push ./notes/<文件名>.md --dir "01 待分类"
```

按 `source_key` 去重，重复推送不会建出第二篇文档。

## 命令一览

| 命令 | 用途 |
| --- | --- |
| `clip-distill doctor [--json]` | 环境体检，分成基础免费 / 可选增强三档 |
| `clip-distill fetch <urls...> [--preview] [--free] [--save] [--out DIR] [--prompt] [--template ...] [--json]` | 采集一个或多个目标 |
| `clip-distill estimate <urls...> [--json]` | 先算账再动手：判重、抓取与转录的费用预览 |
| `clip-distill distill <md_path> [--overflow error\|save-raw\|chunk] [--free] [--template ...] [--json]` | 对已落盘的原文重新提炼，不再抓取和转录 |
| `clip-distill batch <urls_file> [--allow-paid] [--distill] [--retry-failed] [--out DIR] [--state FILE] [--report FILE] [--template ...] [--overflow ...] [--push-dir SUBDIR] [--concurrency N] [--json]` | 批量跑清单，断点续跑与按平台熔断 |
| `clip-distill push <md_path> [--dir SUBDIR] [--json]` | 把本地 Markdown 推到思源 |

### 先算账再动手：`estimate`

```bash
clip-distill estimate https://example.com/a https://www.bilibili.com/video/BV1xx411c7mD
```

不联网、不花钱，只按链接形态和目标目录里的缓存做静态分类，把结果分成四档：

| 字段 | 含义 |
| --- | --- |
| `cached_free` | 本地缓存已命中，直接复用，不联网也不花钱 |
| `free_direct` | 网页或公众号正文，可直接抓取，全程免费 |
| `may_need_paid` | 视频或本地音视频，没字幕就得云端转录，按音频时长计费 |
| `unknown` | 既不是可识别链接，也不是本地音视频文件 |

人读的输出里有四档数量和一句隐私去向；加 `--json` 拿到 `total`、`summary`、`items`、`pricing_note`、`data_destination`，逐条带分类理由。它只做判断，不会替你花钱。

### 单篇重试：`distill`

```bash
clip-distill distill ./notes/某篇文章.md
```

只读已落盘的 Markdown，不重新抓取、不重新转录，适合「当时没提炼、现在补一遍」或者换了模板想重做。

原文超过单次上限（24000 字）时**绝不悄悄截断**，由你用 `--overflow` 选一条路：

```bash
clip-distill distill ./notes/长文.md --overflow error      # 默认：直接报错，什么都不动
clip-distill distill ./notes/长文.md --overflow save-raw   # 保留原文，只加「待整理 / 超长原文」标签
clip-distill distill ./notes/长文.md --overflow chunk      # 分段提炼后合并，逐段都标出所属范围
```

重跑是安全的：程序会先从文末 `<details>` 里取回原始正文，不会在折叠块里套折叠块，也不会把已有的覆盖说明弄丢。

### 批量跑清单：`batch`

`urls.txt` 每行一个链接，空行和 `#` 开头的行忽略：

```text
# 本周要看的
https://example.com/some-article
https://www.bilibili.com/video/BV1xx411c7mD
```

```bash
clip-distill batch urls.txt                           # 默认免费采集，不扣一分钱
clip-distill batch urls.txt --distill --allow-paid     # 采集后接着提炼
clip-distill batch urls.txt --retry-failed             # 只补跑上次失败或暂停的条目
```

- **默认免费安全**：不加 `--allow-paid` 就清空付费密钥，不碰云端转录。无字幕视频会记为失败并写明原因，不会偷偷扣费。
- **`--allow-paid`**：明确授权付费的 ASR 与 LLM。`--distill` 必须同时加它，否则程序直接报 `E_PAID_BLOCKED` 拒绝——防止脚本里手滑花钱。
- **断点续跑**：进度写进 `<输出目录>/.batch_state.jsonl`（用 `--state` 可改）。中断后重跑同一条命令，已完成的跳过，只补缺失的步骤；本地文件还在就不重新抓、不重新转录。
- **`--retry-failed`**：只重跑上次状态为失败或暂停的条目，不影响已完成的。
- **按平台独立熔断**：目标先按 douyin / bilibili / wechat / web / local 分组。同一平台连续 3 条撞上风控或限流，就只暂停这个平台，其他平台照常跑完；该平台只要有一条成功，计数就清零。
- **结束后写报告**：默认生成 `<输出目录>/batch_report.md`（`--report` 可改），里面有总览、已暂停平台、成功清单、失败清单，以及一条可直接复制的重试命令。
- **其余参数**：`--out` 换输出目录，`--template` 选提炼模板（默认 tutorial），`--overflow` 选超长处理（默认 error），`--push-dir` 指定思源目录（配了 `SIYUAN_TOKEN` 才会推），`--concurrency` 设并发数（默认 4；平台内串行，平台间并发）。
- **`--json`**：打印机器可读汇总，含目标总数、完成 / 跳过 / 失败 / 暂停四档计数、已熔断平台、`state_file` 与 `report_path`，逐条明细在 `items` 里。

## 平台能力矩阵

| 平台 | 内容类型 | 免费 / 需密钥 | 所需凭据 | 已知限制 |
| --- | --- | --- | --- | --- |
| 公开网页、博客 | 图文正文 | 免费 | 无 | 需要登录、强反爬、付费墙的页面抓不到 |
| 微信公众号 | 图文文章 | 免费 | 无 | 仅限公开可访问的文章；访问过频会触发验证或提示环境异常 |
| B 站 | 有字幕视频（UP 主字幕 / AI 字幕） | 免费 | 无 | 没有字幕的视频不走免费路径 |
| B 站 | 无字幕视频 | 需密钥（自付 ASR 费用） | `ASR_API_KEY` + `ffmpeg` | 音频分片会上传到你的 ASR 服务商，时长越长费用越高 |
| 抖音 | 公开短视频 | 免费可拿元信息与平台自带文案；完整转录需密钥 | 高频 / 批量推荐配 DTK（`DTK_API_URL`）；部分链接需 cookie | 零 Docker 可用 `yt-dlp + cookies.txt` 降级尝试但易 403；图文作品没有音轨 |
| 任意平台 | 本地音视频文件 | 需密钥（自付 ASR 费用） | `ASR_API_KEY` + `ffmpeg` | 不上传整段视频，只上传抽出的低码率音频分片 |
| 任意平台 | 自动提炼成结构化笔记 | 需密钥（自付 LLM 费用） | `LLM_API_KEY` | 不想配就用 `--prompt` 交给网页版 AI |
| 思源笔记 | 推送入库（可选插件） | 免费 | `SIYUAN_API_URL` / `SIYUAN_TOKEN` / `SIYUAN_NOTEBOOK_ID` | 需要思源正在运行 |

关于 cookie：B 站公开视频通常不需要；会员内容、收藏夹、抖音登录态需要。推荐导出 Netscape 格式的 `cookies.txt`，在 `.env` 里写 `YTDLP_COOKIES_FILE=./cookies.txt`，比让程序直接读浏览器数据库稳。Windows 上 Chrome 开着时读不到 cookie 属于已知问题，处理见 [`e_cookie_locked`](docs/TROUBLESHOOTING.md#e_cookie_locked)。

### 抖音 DTK 预期（先把话说在前面）

- **网页、公众号、B 站带字幕视频：零 Docker 即用**。这三类不需要安装 Docker，也不需要 DTK，`clip-distill fetch <url> --free --save` 直接抓。
- **高频 / 批量抓抖音：推荐配 `Douyin_TikTok_Download_API`（DTK）**。首选 **Docker 一键启动**（Windows 用户注意：Docker Desktop 安装位置和镜像/数据目录建议都放 D 盘，在 Docker Desktop → Settings → Resources → Advanced → Disk image location 改到 D 盘，避免镜像和容器数据占满 C 盘）；不想用 Docker 再用**源码方式**跑，按 DTK 仓库说明安装依赖并启动。
- 当前版本按 DTK **v4 风格接口**调用（无 Key 走 `/api/hybrid/video_data`，有 Key 走 `/api/v1/douyin/video`）：可直接用 v4 镜像，例如 `docker run -d --name dtk-v4 --restart unless-stopped -p 8080:80 evil0ctal/douyin_tiktok_download_api:V4.1.2`，或跑 v4 分支源码；然后把服务地址填入 `.env` 的 `DTK_API_URL`（上例即 `http://127.0.0.1:8080`），有鉴权再填 `DTK_API_KEY`。上游 v5 的接口已改为 `/api/v1/parse` 等新路径，不能直接对接，请用 v4 兼容版本或等适配。v4 镜像内置 cookie 可能过期，首次使用按 DTK 仓库说明换成自己的抖音登录态 cookie。
- **不配 DTK 只能降级尝试**：程序会用 `yt-dlp + cookies.txt` 去试，抖音风控严，**容易 403**；偶尔抓几条可以碰碰运气，高频 / 批量请直接配 DTK，遇到 403 不要连续重抓。排障见 [`dtk_unreachable`](docs/TROUBLESHOOTING.md#dtk_unreachable) 与 [`e_douyin_403`](docs/TROUBLESHOOTING.md#e_douyin_403)。

## 跨 Agent 使用

**本地终端 Agent**（Cursor、Claude Code、Codex、Antigravity、WorkBuddy 等）：把本目录放进 Agent 的 Skill 目录，或在项目里直接打开。Agent 读 `SKILL.md` 就能按标准流程跑命令。

**网页版 ChatGPT / Claude**：网页版跑在云端，碰不到你本机的文件和命令，所以不要指望它自动连本机。正确用法是让本地 Agent 或你自己执行：

```bash
clip-distill fetch <url> --free --prompt
```

导出干净原文和提炼指令，再粘贴到网页版对话框里。

**任意支持 SKILL 的 Agent**：`SKILL.md` 是纯 Markdown + YAML Frontmatter，没有绑定特定厂商，直接读取即可。

## 数据去向与隐私

- **留在本地**：网页与公众号正文抓取、字幕下载、Markdown 写入、按 `source_key` 去重。cookie 只在本机读取，随请求发往目标网站，不经过本项目的任何服务器。
- **会发到云端**：开启语音转录时，音频分片发到你配置的 ASR 服务商；批量提炼时，原文发到你配置的 LLM 服务商；推送时，笔记发到你自己的思源地址。
- **不会发生**：本项目没有中转服务器，没有账号体系，不收集遥测数据。
- **请自己保管**：`cookies.txt` 等同于登录凭证，只放本机，不要提交到 Git，不要发给别人。不想有任何云端调用时，只用 `--free`。

## 常见坑速查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 装不上：缺 `uv`、Python < 3.11，或 Windows `uv sync` 报 TLS `unexpected-eof` | 底座缺失或 TLS 断连 | [`install_failed`](docs/TROUBLESHOOTING.md#install_failed) |
| 开了梯子连不上本机思源 / DTK，或提示缺 `PySocks` | 本地地址被代理接管 | [`local_proxy`](docs/TROUBLESHOOTING.md#local_proxy) |
| 密钥报 401 / 402、填了不生效 | Key 无效 / 余额不足，或 `.env` 放错目录、值带引号空格 | [`key_invalid`](docs/TROUBLESHOOTING.md#key_invalid) |
| 抖音抓取提示 DTK 不可用 | 服务没启动、地址不对或 DTK 版本不匹配 | [`dtk_unreachable`](docs/TROUBLESHOOTING.md#dtk_unreachable) |
| 提示找不到 ffmpeg | 没装或没进 PATH | [`e_ffmpeg_missing`](docs/TROUBLESHOOTING.md#e_ffmpeg_missing) |
| 视频抓不了，说没密钥 | 视频无字幕，需要云端转录 | [`e_asr_key_missing`](docs/TROUBLESHOOTING.md#e_asr_key_missing) |
| Windows 上读不到 Chrome cookie | Chrome 运行时锁住 cookie 数据库 | [`e_cookie_locked`](docs/TROUBLESHOOTING.md#e_cookie_locked) |
| 抖音下载返回 403 | 防盗链或风控 | [`e_douyin_403`](docs/TROUBLESHOOTING.md#e_douyin_403) |
| 公众号提示环境异常 | 访问频繁、文章删除或违规 | [`e_wechat_blocked`](docs/TROUBLESHOOTING.md#e_wechat_blocked) |
| 笔记只有一部分内容 | 懒加载、字幕截断、分段失败 | [`e_partial_content`](docs/TROUBLESHOOTING.md#e_partial_content) |
| 推送思源失败 | 思源没启动或配置不对 | [`e_siyuan_offline`](docs/TROUBLESHOOTING.md#e_siyuan_offline) |
| 思源里多出同名空目录 | 标题里的 `/` 被当成目录分隔符 | [`docs/siyuan-api-notes.md`](docs/siyuan-api-notes.md#1-标题里的--和--会被当成目录分隔符) |
| 同一篇推送建出两份文档 | 思源 SQL 索引有延迟 | [`docs/siyuan-api-notes.md`](docs/siyuan-api-notes.md#3-sql-查询有延迟短时间连推同一来源会重复建文) |

完整错误码与逐条排障步骤（每条都带「为什么 / 丢了什么 / 3 步解决」）见 [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md)。

## 文档

- [`SKILL.md`](SKILL.md)：Agent 调度规范、三条铁律、落库约定
- [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md)：结构化排障手册
- [`docs/siyuan-api-notes.md`](docs/siyuan-api-notes.md)：思源 API 实测踩坑指南
- [`examples/`](examples/)：两篇可直接对照的成品样例
- [`CONTRIBUTING.md`](CONTRIBUTING.md)：环境搭建、自检项与 Issue 模板
- [`LICENSE`](LICENSE)：MIT
- `templates/`：教程、观点拆解、深度长文三套提炼模板
