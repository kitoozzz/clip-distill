---
name: clip-distill
description: 把公开网页、公众号文章和带字幕视频采集为干净 Markdown（默认存本地，兼容 Obsidian），可选云端转录、AI 提炼与思源推送。当用户发来链接要求保存、提炼或归档成笔记时使用。
---

# Clip-Distill

一套「采集 → 提炼 → 落库」的固定流程。本文档面向支持 SKILL 的 Agent：WorkBuddy、Cursor、Claude Code、Codex、Antigravity 等均可直接读取本文件执行。

## 首次自然语言安装与初始化流程

用户说「帮我安装 clip-distill」「装好并帮我抓第一篇笔记」时，按下面顺序执行，全程用大白话汇报进度，不要一上来甩一堆命令。

1. **先查底座**：确认 `uv` 可用（`uv --version`）且 Python 版本 ≥ 3.11（`python --version` 或 `uv python find 3.11`）。缺 `uv` 就安装（Windows：`powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`；macOS/Linux：`curl -LsSf https://astral.sh/uv/install.sh | sh`），Windows 装完重开终端；缺 Python 3.11+ 先执行 `uv python install 3.11`，不要让用户在低版本 Python 上硬装。
2. **再装依赖**：进入项目目录执行 `uv sync`。Windows 下若遇到 TLS 断连（常见报错 `unexpected-eof`、`tls handshake eof`、`error sending request`），自动改用 `uv sync --system-certs` 重试；仍失败再换国内镜像重试：PowerShell 执行 `$env:UV_DEFAULT_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple"; uv sync`（或 `uv sync --default-index https://pypi.tuna.tsinghua.edu.cn/simple`）。两条补救各试一次仍不行就停下，转 `docs/TROUBLESHOOTING.md` 的 [`install_failed`](docs/TROUBLESHOOTING.md#install_failed)，不要原地反复重试。
3. **装完立刻体检**：执行 `clip-distill doctor --json`（源码方式用 `uv run clip-distill doctor --json`），确认 `ok` 为 `true` 且 `ready_modes` 包含 `free_web`，并把「基础免费采集已可用」明确告诉用户。
4. **带用户生成第一篇笔记**：向用户要 1 条免费公开网页链接（用户没有就给一条公开博客或公众号文章示例），执行 `clip-distill fetch <url> --free --save --json`（源码方式命令前加 `uv run`），成功后把标题、`saved_path` 和打开方式告诉用户，形成第一条正反馈。这一步零密钥、零费用，**不要提前索要任何密钥、Token 或 Cookie**。

## 三条 Agent 铁律

1. **先体检**：首次使用、或任何一次命令失败，先跑 `clip-distill doctor --json`，确认缺什么，再动别的。
2. **报错先查手册**：拿到任意 `error_code`，必须先读 `docs/TROUBLESHOOTING.md` 里同名章节，用大白话一步步带用户解决；严禁把报错堆栈、原始 stderr 直接甩给用户。
3. **不擅自花钱、不编内容**：未经用户明确同意，严禁自动去掉 `--free` 去触发付费转录或付费 LLM；若返回 `coverage != "full"` 或 `partial == true`，必须在笔记开头如实写明「覆盖缺口」，不得脑补未读取到的内容。

## 隐私信息与密钥的人性化引导规范

1. **按需索取，不提前要密钥**：用户只是抓公开网页、公众号文章、带字幕视频时，全程走 `--free`，**绝不提前索要**任何 API Key、Token、Cookie，也不要催用户注册或充值。只有用户明确要「无字幕视频转录 / 自动提炼 / 推送思源 / 高频抓抖音」时，才只说明对应的那一项。
2. **先讲清楚再去填**：真要填 `.env` 时，先用两三句大白话讲清三件事——① 这项配置解决什么问题；② 去哪拿（服务商后台路径 / 思源「设置 → 关于」/ 浏览器插件导出）；③ 大概费用或免费额度。不要只丢一个变量名让用户自己猜。
3. **双通道安全填写，让用户选**：
   - **方式 A（最安全，优先推荐）**：由 Agent 把项目根目录的 `.env.example` 复制成 `.env`（已存在先问用户是否覆盖），把 `.env` 的完整路径告诉用户，能帮打开就帮打开；用户自己填完保存后回复「填好了」。密码、Key、Cookie 全程不进聊天框。
   - **方式 B（图省事，用户明确选才给）**：用户把值发给 Agent 代写。先承诺：只写入本机 `.env`，**绝不上传或提交到 Git**，**不回显明文**（回复、日志、报错里只显示 `***` 或前缀）；写完后只告诉用户写在哪个文件、哪个变量，不再复述密钥本身。
   - 两条路都提醒：`.env` 必须放在项目根目录（命令运行目录，程序会从当前目录往上找 `.env`）；值不要加引号、不要留多余空格；`.env` 已被 `.gitignore` 忽略，不要外发或截图。
4. **填完立刻体检并给正反馈**：保存后马上跑 `clip-distill doctor --json`，看对应 check 是否变 `ok`、`ready_modes` 是否多出对应能力；成功就明确告诉用户「已经生效」，失败按 `docs/TROUBLESHOOTING.md` 对应章节带用户修，不要反复追问密钥。

## 标准流程

### 1. 体检

```bash
clip-distill doctor --json
```

读返回里的 `ok` 和 `ready_modes`：`ok` 为 `true` 就说明基础免费采集可用；缺什么看 `checks`，每条都带 `fix_hint`。缺什么按用户实际需求补，不要劝用户把所有密钥都配上——免费档本来就够用。

### 2. 先筛再转

```bash
clip-distill fetch <url> --preview --json
```

一次给 3 条以上链接或一整个收藏夹时，先全部预览，只拿标题、时长、简介或正文开头，列成清单让用户挑，确认后再采集。预览结果 `coverage` 是 `partial`、`partial` 为 `true`，不要拿它当全文。不要一上来就转写，长视频很贵。

### 3. 先算账

不确定这批目标会不会花钱时，先跑：

```bash
clip-distill estimate <url1> <url2> --json
```

不联网、不花钱。结果分四档：

| `category` | 含义 | 能不能直接跑 |
| --- | --- | --- |
| `cached_free` | 本地缓存已命中 | 能，复用即可 |
| `free_direct` | 网页或公众号正文 | 能，全程免费 |
| `may_need_paid` | 视频或本地音视频，没字幕要云端转录 | 先问用户，同意后才加付费参数 |
| `unknown` | 不是可识别链接，也不是本地文件 | 不要把目标直接丢进 `fetch` |

给人读的重点是四档数量；给 Agent 读的重点是 `summary` 和 `items[].reason`。有 `may_need_paid` 就先问用户，不要自己决定花钱。

### 4. 采集原文

零密钥、零云端调用：

```bash
clip-distill fetch <url> --free --save --json
```

- 网页、公众号正文，B 站等带字幕视频，都走这一档。
- 视频没字幕时会返回 `E_PAID_BLOCKED`（免费硬闸拦住了云端转录），这时停下问用户，不要自己加参数硬跑。
- 用户明确同意使用云端转写或自动提炼时，才去掉 `--free`：

```bash
clip-distill fetch <url> --save --json
```

- 用户想用自己网页版 ChatGPT / Claude 时：

```bash
clip-distill fetch <url> --free --prompt --template <tutorial|analysis|article>
```

导出干净原文加提炼指令，由用户自行粘贴，Agent 不要假装能直连网页版模型。

### 5. 提炼笔记

根据内容类型选模板：

| 内容类型 | 模板 |
| --- | --- |
| 实操教程、工具用法、流程 | `tutorial`（`templates/tutorial.md`） |
| 商业、投资、观点拆解 | `analysis`（`templates/analysis.md`） |
| 深度长文、论文精读 | `article`（`templates/article.md`） |

输出要求：

- 顶部 YAML Frontmatter：`title`、`source_key`、`source_url`、`author`、`platform`、`coverage`、`tags`、`captured_at`。
- 正文用模板结构，末尾用 `<details>` 折叠原始转录或原文摘录。
- 折叠块里放**润色稿**：按语义分段，改掉同音错字，删掉 emoji 残留、乱码和语气词堆叠；不改观点、不补事实、不删有信息量的句子，保留第一人称口气；拿不准的专有名词保留原词并记进文末「转录备注」。`summary` 写「原始转录（已润色：修正识别错字并分段，原意未改）」。
- 提炼失败不是失败：仍把原文存成「待整理」笔记，绝不让采集白跑。

已经落盘、但当时没提炼（或想换模板重做）时，用 `distill` 单篇重试，不重新抓取也不重新转录：

```bash
clip-distill distill ./notes/<文件名>.md --template article --json
```

原文超过单次上限（`max_chars`，默认 24000 字）时，程序**不会悄悄截断**，而是按 `--overflow` 处理：

| `--overflow` | 行为 | 什么时候用 |
| --- | --- | --- |
| `error`（默认） | 报 `E_PARTIAL_CONTENT`，原文件一个字不动 | 想先知道有多长、再决定策略 |
| `save-raw` | 原文照留，只补 `待整理` / `超长原文` 标签 | 今天不想花钱，先存档 |
| `chunk` | 分段提炼再合并，每段都带「第 N/M 段」范围说明 | 用户同意多花几段提炼费，且必须完整 |

重跑安全：程序会先从文末 `<details>` 取回原始正文，不会嵌套折叠块，也不会丢掉已有的覆盖说明。`--free` 在 `distill` 里只会直接拒绝（提炼本身要用大模型），别用它做「免费提炼」的指望。

### 6. 批量跑清单

用户给的是文件或一大串链接时：

```bash
clip-distill batch <urls_file> --json
```

- 文件每行一个链接，空行与 `#` 开头的行忽略。
- **默认免费安全**：不加 `--allow-paid` 就清空付费密钥，无字幕视频记为失败并写明原因，不偷偷扣费。
- `--allow-paid`：只有用户明确同意后才加，放开付费的云端转录。
- `--distill`：采集完接着提炼，**必须同时加 `--allow-paid`**，否则直接报 `E_PAID_BLOCKED` 拒绝。
- `--retry-failed`：只重跑上次失败或暂停的条目，已完成的不会被重做、也不会重复花钱。
- 断点续跑靠 `<输出目录>/.batch_state.jsonl`（`--state` 可改）：中断后重跑同一条命令即可，本地文件还在就不重新抓、不重新转录。
- 熔断按平台隔离：同平台连续 3 条撞上风控或限流只暂停这个平台，其他平台照常跑完。
- 跑完看报告 `<输出目录>/batch_report.md`（`--report` 可改），里面有总览、已暂停平台、成功清单、失败清单和一条现成的重试命令。按用户要求挑着补，不要盲目整批重跑。
- 想调提炼参数就配 `--template` / `--overflow`，想顺带推思源就配 `--push-dir`（需要 `SIYUAN_TOKEN`）。

### 7. 落库

先存本地（默认 `OUTPUT_DIR`，通常是 `./notes`），这就是防丢备份，也是 Obsidian 可直接打开的目录。保存前检查目录里有没有相同的 `source_key`。

需要进思源时：

```bash
clip-distill push <md> --dir "<目录>" --json
```

推送前先结合用户思源里**已有的目录**归类，选最接近的一个；拿不准、跨类或用户没指定时放 `01 待分类`，不要自己新建目录，也不要套用写死的分类表。

推送是幂等的：JSON 里 `skipped` 为 `true` 就说明已经有一条同 `source_key` 的文档，不要几秒内连推两次。判断「是否已收录」时按标题模糊比对，不能只看 `custom-source-key`，历史上手动存的笔记没有这个标记。

思源推送的坑（标题斜杠误建目录、SQL 索引延迟、父文档级联删除等）见 [`docs/siyuan-api-notes.md`](docs/siyuan-api-notes.md)，改推送逻辑前必须先读。

## JSON 结果怎么读

- 采集成功：`ok` 为 `true`，结果在 `results` 数组里，每条看 `title`、`platform`、`coverage`、`partial`，用了 `--save` 才看 `saved_path`。
- 采集失败：`ok` 为 `false`，看 `error_code`（大写常量，如 `E_COOKIE_LOCKED`）、`message`、`saved_artifacts`、`next_step`、`help_ref`。
- 预估：`total`、`summary`（`cached_free` / `free_direct` / `may_need_paid` / `unknown` 四个计数）、`items[].category`、`items[].reason`、`pricing_note`、`data_destination`。
- 单篇提炼：`ok`、`mode`（`distilled` / `save-raw`）、`saved_path`、`paid_service_used`、`warnings`（质量提醒，空数组表示没问题）；失败降级时是 `ok` 为 `false` 且带 `fallback: true` 和 `error`。
- 批量：`--json` 给机器可读汇总，看总数、完成 / 跳过 / 失败 / 暂停四档计数、已熔断平台、`state_file` 与 `report_path`，逐条明细在 `items` 里；人读细节看 `batch_report.md`。
- 去 `docs/TROUBLESHOOTING.md#<小写错误码>` 查，例如 `E_COOKIE_LOCKED` 对应 `docs/TROUBLESHOOTING.md#e_cookie_locked`。
- `saved_path` 或 `saved_artifacts` 不为空，说明内容已经在本地。
- `coverage` 取 `full` / `audio_only` / `partial` / `failed`；`partial` 为 `true` 时，看 `missing_reason` 并在笔记开头写明缺口。`audio_only` 表示只看了字幕或转录、没看画面，涉及图表和演示的结论要谨慎。

两篇成品样例可以直接对照写法：[`examples/sample_article.md`](examples/sample_article.md)（`coverage: full`）和 [`examples/sample_video_audio_only.md`](examples/sample_video_audio_only.md)（`coverage: audio_only`，带覆盖说明与润色转录折叠块）。

## 抖音与 DTK 预期（提前跟用户讲清）

- **网页、公众号、B 站带字幕视频：零 Docker 即用**。这三类走 `--free --save` 就行，不要因为「抖音要配引擎」就劝用户装 Docker 或提前配密钥。
- **高频、批量抓抖音：推荐配置 `Douyin_TikTok_Download_API`（DTK）**。首选 **Docker 一键启动**，并主动提醒 Windows 用户把 Docker 安装目录、镜像和数据目录放到 D 盘，别把 C 盘塞满；不想用 Docker 时再用**源码方式**跑（按 DTK 仓库说明安装依赖并启动服务）。启动后把服务地址填进 `.env` 的 `DTK_API_URL`（有鉴权再填 `DTK_API_KEY`），跑 `clip-distill doctor --json` 看到 `ready_modes` 含 `douyin_engine` 即配置成功。
- 当前版本按 DTK v4 风格接口调用（无 Key 走 `/api/hybrid/video_data`，有 Key 走 `/api/v1/douyin/video`）：可用 v4 镜像（如 `evil0ctal/douyin_tiktok_download_api:V4.1.2`，示例 `docker run -d --name dtk-v4 -p 8080:80 evil0ctal/douyin_tiktok_download_api:V4.1.2`，对应 `DTK_API_URL=http://127.0.0.1:8080`）或 v4 分支源码；上游 v5 只提供 `/api/v1/parse` 等新接口时需换兼容版本或等适配。v4 镜像内置 cookie 可能过期，首次使用需按 DTK 仓库说明换成自己的抖音登录态 cookie。
- **不配 DTK 只能降级尝试**：程序会用 `yt-dlp + cookies.txt` 去试，抖音风控严，**容易 403**；偶尔抓几条可以碰碰运气，高频/批量请直接配 DTK，遇到 403 不要连续重抓，先看 [`e_douyin_403`](docs/TROUBLESHOOTING.md#e_douyin_403) 和 [`dtk_unreachable`](docs/TROUBLESHOOTING.md#dtk_unreachable)。
- DTK 没启动、地址填错、Docker Desktop 没开、本机代理拦截，都会表现成接口不可用或解析失败；先跑 `clip-distill doctor --json`，再按排障手册处理。

## 数据去向（如实告知用户）

- 本地完成：网页与公众号正文抓取、字幕下载、Markdown 写入与去重。
- 云端发生：开启转录时，音频分片发到用户配置的 ASR 服务商；开启提炼时，原文发到用户配置的 LLM 服务商；推送时，笔记发到用户自己的思源地址。
- 本项目没有中转服务器，也不收集遥测。`cookies.txt` 只在本机使用，不要上传、不要提交到 Git。
- 敏感内容建议只走 `--free` 存原文。

## 边界

- 不做付费墙、会员内容、登录限制的绕过；用户本人有权限时用他自己的 cookie。
- 不承诺所有视频零配置可用；没字幕的视频必须有 ASR 密钥。
- B 站公开视频不需要 cookie；会员内容、收藏夹、抖音登录态需要。优先导出 `cookies.txt`，在 `.env` 写 `YTDLP_COOKIES_FILE=./cookies.txt`，不要依赖直接读浏览器数据库。Windows 上 Chrome 运行时读不到 cookie 是已知坑，处理见 [`e_cookie_locked`](docs/TROUBLESHOOTING.md#e_cookie_locked)。
