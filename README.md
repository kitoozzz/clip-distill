# Clip-Distill

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
![CI](https://github.com/kitoozzz/clip-distill/actions/workflows/ci.yml/badge.svg)

把公开网页、公众号文章和带字幕视频，变成干净的 Markdown 笔记。默认存本地，Obsidian 直接可用；思源笔记是可选推送插件。

零配置就能抓公开内容；需要转录、自动提炼或推送时，再按需配置自己的密钥。

## 一张表看懂 4 大平台

| 平台 / 内容 | 采集技术 | Docker / Key | 费用与说明 |
| --- | --- | --- | --- |
| 公开网页 / 微信公众号 | `trafilatura` 直抓正文 | 零 Docker、零 Key | 免费；`--free --save` 直接抓 |
| B 站带字幕视频 | `yt-dlp` 取字幕 | 零 Docker、零 Key | 免费；仅登录 / 会员内容需导出 `cookies.txt` |
| B 站无字幕视频 / 本地音视频 | `yt-dlp` + `ffmpeg` + 云端 ASR | 零 Docker，仅 `ASR_API_KEY` | 按音频时长自付 ASR 费用 |
| 抖音 | DTK v5（唯一稳定方案，必配）+ 云端 ASR（无文案时） | 需自建 DTK；`DTK_API_URL` / `DTK_API_KEY`，无文案再加 `ASR_API_KEY` | 一步步搭建见 [`docs/dtk-setup.md`](docs/dtk-setup.md)；没配 DTK 不默认拿大概率 403 的 `yt-dlp` 白试 |

> 支持边界：小红书、付费专栏、强制登录墙、直播流目前不在原生支持范围，不承诺绕过。当前完整链路已在 Windows 实测通过；macOS / Linux 按同一套命令运行，欢迎反馈环境问题。

- 成品样例：[`examples/sample_article.md`](examples/sample_article.md)（网页长文，零密钥）· [`examples/sample_video_audio_only.md`](examples/sample_video_audio_only.md)（带字幕视频，`coverage: audio_only`）
- 踩坑记录：[`docs/siyuan-api-notes.md`](docs/siyuan-api-notes.md)（思源 API 实测 5 个坑）
- 参与开发：[`CONTRIBUTING.md`](CONTRIBUTING.md)（环境、自检、Issue 模板）

## 在 AI Agent 中一句话安装

把本项目的 GitHub 地址和下面这句话一起发给 Cursor / Claude Code / Codex / Antigravity / WorkBuddy 等本地 Agent（如果已经下载到本地，在项目目录里直接发也行）：

> 帮我安装并初始化这个项目 https://github.com/kitoozzz/clip-distill ：先问我装到哪个目录并拉取到本地；再检查 `uv` 和 Python 3.11+、执行 `uv sync`（Windows 遇 TLS 断连自动改用 `--system-certs` 或国内镜像）；装完跑 `clip-distill doctor --json`，并帮我免费试抓一篇公开网页笔记（我没给链接就先拿公开示例跑通）。跑通后再用大白话告诉我有哪些可选功能（无字幕转录、抖音 DTK、思源推送、批量大模型）、怎么安全配密钥、以及能自定义哪些提炼提示词和格式。全程不要让我把密钥发进聊天框。

更短的一句版：

> 帮我下载并装好 Clip-Distill（https://github.com/kitoozzz/clip-distill），按 `SKILL.md` 的首次安装流程带我一步步配置：先跑通免费网页抓取，再让我按需选配 ASR / 抖音 DTK / 思源 / 批量 LLM，全程平实说明、别把密钥贴进聊天框。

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
git clone https://github.com/kitoozzz/clip-distill.git && cd clip-distill
uv sync
uv run clip-distill --help
```

Windows 下如果 `uv sync` 遇到 TLS 断连（如 `unexpected-eof`），改用 `uv sync --system-certs` 重试，仍失败再换国内镜像，详见 [`install_failed`](docs/TROUBLESHOOTING.md#install_failed)。

也可以直接用 `uv tool` 从 GitHub 全局安装：

```bash
uv tool install git+https://github.com/kitoozzz/clip-distill.git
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

在工作区外 `~/.config/clip-distill/.env`（或项目 `.env`）里填 `SIYUAN_API_URL`、`SIYUAN_TOKEN`、`SIYUAN_NOTEBOOK_ID` 后：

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

## 抖音 DTK 怎么配（必配）

抖音只认 **DTK v5** 稳定方案：按 [`docs/dtk-setup.md`](docs/dtk-setup.md) 启动服务（Docker 优先，Windows 数据目录放 D 盘）→ 初始化管理员 → 签发 Key → 导入**小号** Cookie / 身份池（UA 用 Chrome/154）→ 用 `/api/v1/douyin/trending` 自检。配置写进工作区外 `~/.config/clip-distill/.env` 的 `DTK_API_URL` 与 `DTK_API_KEY`，跑 `clip-distill doctor --json` 看到 `douyin_engine` 即生效。

关于 cookie：B 站公开视频通常不需要；会员内容、收藏夹、抖音登录态需要。推荐导出 Netscape 格式的 `cookies.txt` 后写 `YTDLP_COOKIES_FILE=./cookies.txt`。Windows 上 `YTDLP_COOKIES_FROM_BROWSER` 保持留空（填 `chrome` 必报锁库），Chrome v20 的 App-Bound 加密无法外部解密、不要复制 Chrome Profile 目录；详见 [`e_cookie_locked`](docs/TROUBLESHOOTING.md#e_cookie_locked)。

## 接 Agent 后的提炼成本策略

采集和提炼分开算账：

- **单篇 + 当前模型便宜、上下文吃得下**：让当前 Agent 直接按 `templates/*.md` 的模板读原文、提炼并写回笔记，不必配置 `LLM_API_KEY`，省掉额外的大模型费用。
- **当前模型较贵，或一次多篇 / 超长正文 / 批量无人值守**：Agent 会先问你是否改配便宜的外部 LLM（如 DeepSeek，`LLM_API_BASE` + `LLM_API_KEY` + `LLM_MODEL`），确认后再走 `clip-distill distill` 或 `clip-distill batch --distill --allow-paid`；未经同意不会调用付费 LLM。
- **不想配任何 LLM**：用 `--prompt` 导出干净原文和提炼指令，交给网页版 AI 或自己整理。

## 按你的习惯定制

跑通第一篇笔记后，以下几处都可以按你自己的工作流修改，也可以直接用自然语言让 Agent 帮你改：

- **提炼提示词与笔记格式**：内置 `templates/tutorial.md`（实操教程）、`templates/analysis.md`（观点拆解）、`templates/article.md`（深度长文）三套模板。直接编辑这些 Markdown 文件即可修改提炼维度、语气和标题结构，也可以告诉 Agent「按我习惯的格式改一下模板」。
- **保存目录（对接 Obsidian）**：在 `~/.config/clip-distill/.env` 里设置 `OUTPUT_DIR=<你的 Obsidian Vault 文件夹>`，或每次运行时传 `--out <目录>`，抓完就能直接在 Obsidian 里看到。
- **超长文与归档习惯**：`distill` / `batch` 支持 `--overflow error|save-raw|chunk` 控制超长文怎么处理；推思源时用 `--dir` 指定目录，不确定时默认进 `01 待分类`。

## 升级与彻底卸载

- **升级**：进入项目目录执行 `git pull && uv sync`（Windows 遇 TLS 断连加 `--system-certs`）。
- **卸载**：本项目不往系统乱写注册表或全局配置。直接删掉项目文件夹和 `~/.config/clip-distill/.env` 即可彻底清理（你自己的 `notes/` 笔记目录记得先备份）；如果额外搭了抖音 DTK，在 DTK 目录执行 `docker compose -p dtk -f docker/compose.yml down -v` 即可连同容器与数据卷一并移除。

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
- **密钥最佳实践**：优先把 Key / Token 放到工作区外 `~/.config/clip-distill/.env`（Windows 为 `%USERPROFILE%\.config\clip-distill\.env`），或只在自己终端里临时注入（如 PowerShell 先 `$env:ASR_API_KEY="..."` 再亲自运行命令，关终端即销毁）。**绝不把密钥、Token、Cookie 粘进聊天框**，进了就算已泄露，必须立刻吊销重发；不要用 `setx` 写全局系统环境变量；每个 Key 最小权限、可单独吊销并定期轮换。Agent 只允许跑 `clip-distill doctor --json` 验活，不读取、不打印 `.env` 原文。
- **Cookie 安全**：只放本机、不提交 Git、不发给别人，等同登录凭证；用**小号**导出并检查过期时间（`expires_at`）。Windows 上 `YTDLP_COOKIES_FROM_BROWSER` 留空，改用导出的 `cookies.txt` 和 `YTDLP_COOKIES_FILE`；不要复制或指向 Chrome Profile 目录（Chrome v20 App-Bound 加密无法外部解密）。不想有任何云端调用时，只用 `--free`。

## 常见坑速查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 装不上：缺 `uv`、Python < 3.11，或 Windows `uv sync` 报 TLS `unexpected-eof` | 底座缺失或 TLS 断连 | [`install_failed`](docs/TROUBLESHOOTING.md#install_failed) |
| 开了梯子连不上本机思源 / DTK，或提示缺 `PySocks` | 本地地址被代理接管 | [`local_proxy`](docs/TROUBLESHOOTING.md#local_proxy) |
| 密钥报 401 / 402、填了不生效 | Key 无效 / 余额不足，或 `.env` 放错目录、值带引号空格 | [`key_invalid`](docs/TROUBLESHOOTING.md#key_invalid) |
| 抖音抓取提示 DTK 不可用 / 401 / 身份池为空 / UA drift | 服务没启动、管理员未初始化、Key 无效、身份池为空或 UA 超过 Chrome/154 | [`dtk_unreachable`](docs/TROUBLESHOOTING.md#dtk_unreachable)、[`docs/dtk-setup.md`](docs/dtk-setup.md) |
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
- [`docs/dtk-setup.md`](docs/dtk-setup.md)：抖音 DTK v5 搭建、Cookie/UA 与自检指南
- [`docs/siyuan-api-notes.md`](docs/siyuan-api-notes.md)：思源 API 实测踩坑指南
- [`examples/`](examples/)：两篇可直接对照的成品样例
- [`CONTRIBUTING.md`](CONTRIBUTING.md)：环境搭建、自检项与 Issue 模板
- [`LICENSE`](LICENSE)：MIT
- `templates/`：教程、观点拆解、深度长文三套提炼模板
