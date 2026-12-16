---
name: clip-distill
description: 把公开网页、公众号文章和带字幕视频采集为干净 Markdown（默认存本地，兼容 Obsidian），可选云端转录、AI 提炼与思源推送。当用户发来链接要求保存、提炼或归档成笔记时使用。
---

# Clip-Distill

一套「采集 → 提炼 → 落库」的固定流程。本文档面向支持 SKILL 的 Agent：WorkBuddy、Cursor、Claude Code、Codex、Antigravity 等均可直接读取本文件执行。

## 一张表看懂 4 大平台技术与配置

| 平台 / 内容 | 采集技术 | Docker / Key | 费用与使用要点 |
| --- | --- | --- | --- |
| 公开网页 / 微信公众号 | `trafilatura` 直抓正文 | 零 Docker、零 Key | 免费；直接 `--free --save --json` |
| B 站带字幕视频 | `yt-dlp` 取字幕 | 零 Docker、零 Key | 免费；仅登录 / 会员内容需导出 `cookies.txt` |
| B 站无字幕视频 / 本地音视频 | `yt-dlp` + `ffmpeg` + 云端 ASR | 零 Docker、仅需 `ASR_API_KEY` | 按音频时长自付 ASR 费用；只上传抽出的低码率音频分片 |
| 抖音 | DTK（唯一稳定方案，必配）+ 云端 ASR（无文案时） | 需自建 DTK v5，配 `DTK_API_URL` / `DTK_API_KEY`；无文案再加 `ASR_API_KEY` | DTK 一步步搭建见 [`docs/dtk-setup.md`](docs/dtk-setup.md)；没配 DTK 直接引导搭建，不再默认拿大概率 403 的 `yt-dlp` 白试 |

自动提炼与思源推送属于可选增强，按后文密钥规范和成本决策决定是否配置。

## 首次自然语言安装与初始化流程

用户发来本项目 GitHub 链接，或说「帮我安装 clip-distill」「装好并帮我抓第一篇笔记」时，按下面顺序一步步带用户完成。

**对话与引导原则（全程遵守）：**

- 语气平实平和，用大白话汇报每一步进度和结果，不要一上来甩一堆命令行和专业术语。
- 每次只问一件事；每完成一步，明确告诉用户「现在已经能做什么了」以及「下一步你想做什么」。
- 给用户发需要亲自执行的终端命令前，先看用户的系统与终端：Windows PowerShell 自动转成原生 PowerShell 写法（`$env:...`、`curl.exe` 等），不要把 Bash 的 `export`、`cat <<EOF` 直接甩给 PowerShell 用户。
- 未经用户明确同意，绝不擅自触发任何付费接口或索要密钥。

**初始化 6 步闭环：**

1. **自动拉取项目（若本地还没有）**：用户只给了 GitHub 链接时，先问一句想装到哪个文件夹（给出默认建议路径）。检查 `git --version`：有 `git` 就执行 `git clone <仓库地址>` 并进入目录；没装 `git` 就引导用户装 `git` 或直接下载仓库 ZIP 解压后再进入目录。
2. **检查底座并装依赖**：确认 `uv` 可用（`uv --version`）且 Python 版本 ≥ 3.11（`python --version` 或 `uv python find 3.11`）。缺 `uv` 就安装（Windows：`powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`；macOS/Linux：`curl -LsSf https://astral.sh/uv/install.sh | sh`），Windows 装完重开终端；缺 Python 3.11+ 先执行 `uv python install 3.11`。然后进入项目目录执行 `uv sync`；Windows 下若遇到 TLS 断连（`unexpected-eof`、`tls handshake eof`、`error sending request`），自动改用 `uv sync --system-certs` 重试，仍失败换国内镜像重试（PowerShell：`$env:UV_DEFAULT_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple"; uv sync`）。两条补救各试一次仍不行就停下，转 `docs/TROUBLESHOOTING.md` 的 [`install_failed`](docs/TROUBLESHOOTING.md#install_failed)。
3. **体检并跑通第一篇免费笔记**：执行 `clip-distill doctor --json`（源码方式前加 `uv run`），确认 `ok` 为 `true` 且 `ready_modes` 含 `free_web`。接着带用户跑通第一篇笔记：如果用户还没给链接，主动问「发我一篇你想收藏的公开文章，或者我先拿 `https://example.com` 帮你试跑一遍」，执行 `clip-distill fetch <url> --free --save --json`，成功后告诉用户标题、`saved_path` 和怎么打开。这一步零密钥、零费用，不要提前要任何 Key 或 Cookie。
4. **亮出选配菜单，让用户按需挑选**：第一篇跑通后，用大白话告诉用户接下来有哪些可选配置，让用户选自己需要的档位（可多选，也可以都不选直接开始用）：
   - **A. 只抓公开网页、公众号、B 站带字幕视频**：零配置、零费用，现在就能直接用。
   - **B. 还要抓无字幕视频 / 本地音视频**：需要本机有 `ffmpeg`，再配一个云端语音转录密钥（`ASR_API_KEY`，按音频时长自付）。
   - **C. 还要抓抖音**：抖音必须配 DTK v5（按 [`docs/dtk-setup.md`](docs/dtk-setup.md) 一步步搭，首选 Docker，无文案视频再加 `ASR_API_KEY`）。
   - **D. 想把笔记自动推进思源笔记**：配思源地址、Token 和笔记本 ID（`SIYUAN_API_URL`、`SIYUAN_TOKEN`、`SIYUAN_NOTEBOOK_ID`）。
5. **按选择安全配置密钥，并确认提炼方式**：
   - 只针对用户勾选的项，逐项讲清「用来干嘛、去哪获取、要不要花钱」，然后严格按后文「密钥与隐私数据公认安全规范」引导用户自己写入 `~/.config/clip-distill/.env`（或零落盘终端注入），用户填好后只跑 `clip-distill doctor --json` 验活。
   - 接着主动问一句提炼方式：如果当前 Agent 模型便宜，说明「单篇内容我可以直接按模板帮你提炼，不用多配大模型 Key」；如果当前模型较贵，或用户以后要一次批量处理很多篇，询问是否愿意单独配一个便宜的外部 LLM（如 DeepSeek，`LLM_API_BASE`、`LLM_API_KEY`、`LLM_MODEL`），同样走安全配置路径，未经同意不配也不调用。
6. **告知可定制项，给出开口示范**：配置收尾后，用几句话告诉用户以后随时可以按自己习惯改：
   - **提炼提示词和笔记格式**：内置 `templates/tutorial.md`（教程）、`analysis.md`（观点分析）、`article.md`（长文精读），可以直接改这三个文件，或者直接对 Agent 说「以后按我这个结构/风格整理」让它改模板或新建自定义模板。
   - **保存位置**：改 `OUTPUT_DIR` 就能直接存进 Obsidian 笔记库，采集完立刻可见。
   - **归档与超长策略**：可约定思源常用目录，以及超长原文默认报错、留原文还是分段提炼。
   - 最后给用户 3~4 句平时怎么开口用的示范：例如「帮我收这篇链接」「先帮我看看这 5 条链接里哪些要花钱」「把教程模板改成我习惯的格式」「帮我把这份链接清单批量存下来」。

## 三条 Agent 铁律

1. **先体检**：首次使用、或任何一次命令失败，先跑 `clip-distill doctor --json`，确认缺什么，再动别的。
2. **报错先查手册**：拿到任意 `error_code`，必须先读 `docs/TROUBLESHOOTING.md` 里同名章节，用大白话一步步带用户解决；严禁把报错堆栈、原始 stderr 直接甩给用户。
3. **不擅自花钱、不编内容**：未经用户明确同意，严禁自动去掉 `--free` 去触发付费转录或付费 LLM；若返回 `coverage != "full"` 或 `partial == true`，必须在笔记开头如实写明「覆盖缺口」，不得脑补未读取到的内容。

## 密钥与隐私数据公认安全规范

### 三条绝对红线

1. **密钥 / Token / Cookie 永远不进聊天框**：不要粘贴到对话、群聊、Issue、截图，也不要让 AI「代写进文件」。一旦进了聊天框就视为已经泄露，必须立刻到服务商后台吊销并重新签发，继续使用旧值不算补救。
2. **严禁 Agent 读取或打印 `.env` 原文**：不要 `type` / `cat` / `Get-Content`，不要回显变量值、不要写进日志或报错。验证配置只允许跑 `clip-distill doctor --json`，看 `ready_modes` 和 `checks[].status`。
3. **严禁 `setx` 写全局系统环境变量**：不要写用户级或系统级永久变量。每个 Key 按最小权限单独申请、可单独吊销，并定期轮换；怀疑泄露或不再使用就立即吊销重发。

### 两种推荐注入方式（由用户自己完成）

- **方式 1：工作区外独立密钥文件（优先推荐）**
  - 路径：`~/.config/clip-distill/.env`；Windows 为 `%USERPROFILE%\.config\clip-distill\.env`。
  - Agent 只告诉用户完整路径和要填的变量名（不要索取值），用户自己创建、填写、保存后回一句「填好了」。
  - 随后 Agent 只跑 `clip-distill doctor --json` 验活，不读、不打印该文件；看到对应 `check` 变 `ok`、`ready_modes` 多出能力后告诉用户「已经生效」。
- **方式 2：零落盘终端临时注入（不想留文件时）**
  - Agent 写好完整命令，由用户在自己的终端里临时设置变量并**亲自运行**，关掉终端即销毁。
  - PowerShell 示例：`$env:ASR_API_KEY="<你的密钥>"; uv run clip-distill fetch <url> --save --json`；macOS / Linux 示例：`ASR_API_KEY="<你的密钥>" clip-distill fetch <url> --save --json`。
  - 用户不要把真实值回传给 Agent。
- **进阶可选**：用本地网关代持真实 Key，项目只配置本地网关地址和网关自己的短时凭证；不要把真 Key 写进仓库或聊天框。

### Cookie 安全提醒

- 只使用**小号**导出的 `cookies.txt`，不要用主账号；导出后检查过期时间（`expires_at`），过期立即重导，用完可以退出登录使其失效。
- Windows 上 `YTDLP_COOKIES_FROM_BROWSER` 保持**留空**，改用导出的 `cookies.txt` 并设置 `YTDLP_COOKIES_FILE`；设成 `chrome` 必报锁库。
- 严禁复制或把路径指向 Chrome Profile 目录：Chrome v20 的 App-Bound 加密无法从外部解密，复制目录也拿不到登录态。
- `cookies.txt` 等同登录凭证：只放本机、不提交 Git、不发给任何人。按需索取，不提前要密钥：只抓公开网页、公众号、带字幕视频时全程 `--free`，不要提前索要任何 Key、Token 或 Cookie。

## 标准流程

### 1. 体检

```bash
clip-distill doctor --json
```

读返回里的 `ok` 和 `ready_modes`：`ok` 为 `true` 就说明基础免费采集可用；缺什么看 `checks`，每条都带 `fix_hint`。缺什么按用户实际需求补，不要劝用户把所有密钥都配上——免费档本来就够用。

### 2. 先分流，再决定要不要预览 / 估费

- **单条公开网页 / 公众号 / B 站带字幕视频**：直接免费直抓，不要再先跑 `--preview` 或 `estimate`：

```bash
clip-distill fetch <url> --free --save --json
```

- **单条抖音 / 无字幕视频 / 本地音视频，且用户已配好 DTK（无文案时再配 ASR）**：直接 `--save --json`，不要先跑 `--free` 去撞 `E_PAID_BLOCKED`：

```bash
clip-distill fetch <url> --save --json
```

  没配 DTK 的抖音链接，直接按 [`docs/dtk-setup.md`](docs/dtk-setup.md) 一步步引导搭建，不再默认拿大概率 403 的 `yt-dlp` 白试。

- **批量 3 条以上 / 整份收藏夹 / 长视频（不确定费用）**：才先跑预览或估费，列清单让用户挑、确认费用后再抓。

### 3. 先算账（只用于批量或长视频）

一次给 3 条以上链接、一整个收藏夹，或者单条长视频拿不准要不要转录时，先跑：

```bash
clip-distill estimate <url1> <url2> --json
```

需要看标题/简介/正文开头时再跑 `clip-distill fetch <url> --preview --json`。不联网、不花钱，结果分四档：

| `category` | 含义 | 能不能直接跑 |
| --- | --- | --- |
| `cached_free` | 本地缓存已命中 | 能，复用即可 |
| `free_direct` | 网页或公众号正文 | 能，全程免费 |
| `may_need_paid` | 视频或本地音视频，没字幕要云端转录 | 先问用户，同意后才加付费参数 |
| `unknown` | 不是可识别链接，也不是本地文件 | 不要把目标直接丢进 `fetch` |

给人读的重点是四档数量；给 Agent 读的重点是 `summary` 和 `items[].reason`。有 `may_need_paid` 就先问用户，不要自己决定花钱。预览结果 `coverage` 是 `partial`、`partial` 为 `true`，不要拿它当全文；不要一上来就转写，长视频很贵。

### 4. 采集原文

- 零密钥、零云端调用（网页、公众号、B 站带字幕）：

```bash
clip-distill fetch <url> --free --save --json
```

- 已配好 DTK（无文案时已配 ASR）的单条抖音 / 无字幕 / 本地音视频：直接 `clip-distill fetch <url> --save --json`，不先试 `--free`。
- 免费档返回 `E_PAID_BLOCKED`（内容确实需要云端转录且用户未配或未授权）时，停下问用户，不要自己加参数硬跑。
- 未配 DTK 的抖音链接：先按 [`docs/dtk-setup.md`](docs/dtk-setup.md) 引导搭建；不要在没配 DTK 时默认用 `yt-dlp` 连续试错。
- 用户明确同意使用云端转写或自动提炼后，才去掉 `--free`（缺 ASR 的先按密钥规范补齐）：

```bash
clip-distill fetch <url> --save --json
```

- 用户想用自己网页版 ChatGPT / Claude 时：

```bash
clip-distill fetch <url> --free --prompt --template <tutorial|analysis|article>
```

导出干净原文加提炼指令，由用户自行粘贴，Agent 不要假装能直连网页版模型。

### 5. 提炼笔记

**先做提炼成本决策：**

- **当前 Agent 模型便宜，且一次只提炼 1 篇 / 上下文吃得下**：由当前 Agent 直接按 `templates/*.md` 的结构和本节输出要求自己提炼并写回笔记，不必配置 `LLM_API_KEY`，省掉额外的大模型费用。
- **当前模型较贵，或一次多篇 / 超长正文 / 需要批量无人值守**：主动问用户是否改配便宜的外部 LLM（如 DeepSeek，配 `LLM_API_BASE`、`LLM_API_KEY`、`LLM_MODEL`），再走 `clip-distill distill` 或 `clip-distill batch --distill --allow-paid`；未经同意不要擅自调用付费 LLM。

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

## 抖音与 DTK：唯一稳定方案（提前跟用户讲清）

- **网页、公众号、B 站带字幕视频：零 Docker 零 Key 即用**。这三类走 `--free --save` 就行，不要因为「抖音要配引擎」就劝用户装 Docker 或提前配密钥。
- **抖音：DTK 是唯一稳定方案（必配），无文案时再配云端 ASR**。用户发来抖音链接但还没配 DTK 时，Agent **不要**先默认拿大概率 403 的 `yt-dlp` 去试，直接走 [`docs/dtk-setup.md`](docs/dtk-setup.md) 一步步引导搭建：启动 DTK v5 服务（Docker 优先，Windows 数据目录放 D 盘）→ 初始化管理员 → 签发 Key → 导入小号 Cookie / 身份池 → 需要时配置 Chrome/154 UA → 用 `/api/v1/douyin/trending` 自检。
- DTK v5 接入：把服务根地址（或自定义完整接口路径）填进 `DTK_API_URL`，Key 填进 `DTK_API_KEY`（推荐放工作区外 `~/.config/clip-distill/.env`），再跑 `clip-distill doctor --json`，看到 `dtk_api_url` 为 `ok` 且 `ready_modes` 含 `douyin_engine` 即成功。
- 真实排障要点：`401 UNAUTHENTICATED` 可能是实例未初始化管理员；`IDENTITY_POOL_EXHAUSTED` 在没有 browser profile 时不会 10 秒后自动恢复；`INVALID_PARAM`（drift）是 UA 超过 Chrome/154，导入时直接用 Chrome/154；Chrome v20 App-Bound 无法外部解密、不可复制 Chrome Profile 目录。先查 [`dtk_unreachable`](docs/TROUBLESHOOTING.md#dtk_unreachable)、[`e_douyin_403`](docs/TROUBLESHOOTING.md#e_douyin_403) 和 [`docs/dtk-setup.md`](docs/dtk-setup.md)。
- 配好 DTK（无文案时再加 `ASR_API_KEY`）后，单条抖音直接 `clip-distill fetch <url> --save --json`，不再先跑 `--free` 撞 `E_PAID_BLOCKED`。只有在用户明确愿意试降级路径时，才用 `yt-dlp + cookies.txt` 碰碰运气；遇到 403 不要连续重抓。
- DTK 没启动、地址填错、Docker Desktop 没开、本机代理拦截，都会表现成接口不可用或解析失败；先跑 `clip-distill doctor --json`，再按排障手册处理。

## 数据去向（如实告知用户）

- 本地完成：网页与公众号正文抓取、字幕下载、Markdown 写入与去重。
- 云端发生：开启转录时，音频分片发到用户配置的 ASR 服务商；开启提炼时，原文发到用户配置的 LLM 服务商；推送时，笔记发到用户自己的思源地址。
- 本项目没有中转服务器，也不收集遥测。`cookies.txt` 只在本机使用，不要上传、不要提交到 Git。
- 敏感内容建议只走 `--free` 存原文。

## 边界

- 不做付费墙、会员内容、登录限制的绕过；用户本人有权限时用他自己的 cookie。
- 不承诺所有视频零配置可用；没字幕的视频必须有 ASR 密钥。
- B 站公开视频不需要 cookie；会员内容、收藏夹、抖音登录态需要。优先用**小号**导出 `cookies.txt`，在工作区外密钥文件里写 `YTDLP_COOKIES_FILE=./cookies.txt`，不要依赖直接读浏览器数据库。Windows 上 `YTDLP_COOKIES_FROM_BROWSER` 保持留空（设成 `chrome` 必报锁库）；Chrome v20 的 App-Bound 加密无法外部解密，严禁复制或指向 Chrome Profile 目录。处理见 [`e_cookie_locked`](docs/TROUBLESHOOTING.md#e_cookie_locked)。
