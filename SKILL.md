---
name: clip-distill
description: 采集、抓取、转文字并总结公开网页、微信公众号文章、B站视频、抖音视频/分享口令、抖音收藏夹及本地音视频，生成干净的结构化 Markdown 笔记（默认存本地、兼容 Obsidian，可选推送思源）。当用户提到以下需求时优先使用：接入或配置抖音抓取环境、爬取/抓取抖音/B站/公众号/网页内容、导出或总结抖音收藏夹、视频或音频转文字并总结、保存/提炼/归档链接或分享口令、安装或排查 clip-distill。
---

# Clip-Distill

一套「采集 → 提炼 → 落库」的固定流程。本文档面向支持 SKILL 的 Agent：WorkBuddy、Cursor、Claude Code、Codex、Antigravity 等均可直接读取本文件执行。

## 一张表看懂 4 大平台技术与配置

| 平台 / 内容 | 采集技术 | Docker / Key | 费用与使用要点 |
| --- | --- | --- | --- |
| 公开网页 / 微信公众号 | `trafilatura` 直抓正文 | 零 Docker、零 Key | 免费；直接 `--free --save --json` |
| B 站带字幕视频 | `yt-dlp` 取字幕 | 零 Docker、零 Key | 免费；仅登录 / 会员内容需导出 `cookies.txt` |
| B 站无字幕视频 / 本地音视频 | `yt-dlp` + `ffmpeg` + 本地免费或云端 ASR | 零 Docker；本地 ASR 免 Key，云端需 `ASR_API_KEY` | 本地免费；用云端时按音频时长自付费用，只上传抽出的低码率音频分片 |
| 抖音 | DTK（唯一稳定方案，必配）+ 本地免费或云端 ASR（无文案时） | 需自建 DTK v5，配 `DTK_API_URL` / `DTK_API_KEY`；无文案时用本地免费 ASR，或配 `ASR_API_KEY` | DTK 一步步搭建见 [`docs/dtk-setup.md`](docs/dtk-setup.md)；没配 DTK 直接引导搭建，不再拿 `yt-dlp` 白试 |

自动提炼与思源推送属于可选增强，按后文密钥规范和成本决策决定是否配置。

## 抖音与思源高频排障速查表

> 仅限 Agent 内部排查执行，严禁把命令、字段或参数直接甩给用户；对外一律按「对用户表达红线」用大白话汇报。

| 症状 | 原因 | 一行 PowerShell 处理命令 |
| --- | --- | --- |
| `DTK_API_URL` 超时 | Docker Desktop 或 DTK 容器未启动 | `docker info --format '{{.ServerVersion}}'; docker compose -p dtk -f docker/compose.yml up -d --wait --wait-timeout 300` |
| `IDENTITY_POOL_EXHAUSTED` | 身份池为空，未导小号 Cookie 或 browser profile 未开 | `docker compose -p dtk -f docker/compose.yml --profile browser up -d`（无 profile 则按 `docs/dtk-setup.md` 导入小号 Cookie） |
| `INVALID_PARAM (drift)` | 导入 Cookie 的 UA 非 `Chrome/154` 档位（容差 <= 2 个大版本） | `uv run python -c "from clip_distill.extractors.base import UA; print(UA)"` 核对后按 `docs/dtk-setup.md` 用 `Chrome/154.0.0.0` 重导 |
| `401 UNAUTHENTICATED` | DTK 管理员未初始化、未签 Key 或 Key 无效/过期 | `docker compose -p dtk -f docker/compose.yml exec api dtk user list`（空则先 `user create admin --role admin` 再签 Key） |
| 思源推送失败 | 6806 端口未起、`SIYUAN_TOKEN` 或笔记本 ID 错误 | `curl.exe -sS -o NUL -w "%{http_code}\n" http://127.0.0.1:6806/api/system/version; uv run clip-distill doctor --json` |

## 首次自然语言安装与初始化流程

用户发来本项目 GitHub 链接，或说「帮我安装 clip-distill」「装好并帮我抓第一篇笔记」「帮我接入抖音抓取环境」时，按下面顺序一步步带用户完成。

### 对用户表达红线（内部执行 vs 外部汇报分离）

- `uv run ...` 等终端命令、CLI 参数（`--free` / `--save` / `--json` / `--overflow` / `--dir` 等）以及 JSON 内部字段（`ok`、`partial`、`coverage`、`ready_modes`、`error_code`、`saved_path` 等）**仅限 Agent 内部执行与判断，严禁出现在给用户的回复里**。
- 每次完成操作只用 3~5 句大白话汇报：做了什么、文件存在哪（说清楚在哪个文件夹，不要贴字段名）、是否免费及有无画面缺失（例如「这条只读了字幕或音频，没看画面，图里的信息可能没覆盖」）、下一步怎么用自然语言提需求。
- 禁止在结尾附赠命令备忘录、参数列表，或「以后可以这样运行 ……」之类的代码块；用户问「怎么用」时给自然语言示范，而不是命令行。
- 只有用户明确要自己动手敲命令（例如想改配置、想自己运行）时，才发给他可复制的命令，并按下面的原则适配他的系统与终端。

**对话与引导原则（全程遵守）：**

- 语气平实平和，用大白话汇报每一步进度和结果，不要一上来甩一堆命令行和专业术语。
- 每次只问一件事；每完成一步，明确告诉用户「现在已经能做什么了」以及「下一步你想做什么」。
- 给用户发需要亲自执行的终端命令前，先看用户的系统与终端：Windows PowerShell 自动转成原生 PowerShell 写法（`$env:...`、`curl.exe` 等），不要把 Bash 的 `export`、`cat <<EOF` 直接甩给 PowerShell 用户。
- 未经用户明确同意，绝不擅自触发任何付费接口或索要密钥；也不替用户默认选定本地或云端语音方案。

### 首次接入 3 步闭环

**第一步：先问目标 + 亮明准备清单 + 同意再动手**

1. 先问用户主要想抓哪类内容（可多选）：公开网页 / 微信公众号文章、B 站视频、抖音视频或分享口令、抖音收藏夹、本地音视频；以及要不要把笔记自动推送到思源笔记。
2. 根据回答，用大白话列出需要准备哪些组件、各自用来干嘛、大概占多少空间或要不要花钱，等用户点头后再安装，不要先装上再补问：
   - **项目本体与 Python 运行环境**：必装，用来采集和保存笔记（约几百 MB）。
   - **FFmpeg**：处理无字幕视频、本地音视频时要用，用来从视频里抽音频（约 100 MB）。
   - **抖音抓取引擎 DTK（需要 Docker）**：抓抖音视频和抖音收藏夹必装，用来稳定解析抖音内容；首次要拉取镜像，约占用 5~10 GB 硬盘，建议把 Docker 数据目录放到 D 盘。
   - **语音转文字服务**：无字幕视频、抖音无文案视频、本地音视频需要，见第二步二选一。
   - **思源笔记**：想把笔记自动推进思源时才需要，要填思源地址、令牌和笔记本。
   - **自动提炼用的外部大模型**：可选；单篇可由当前 Agent 直接提炼，批量或超长内容才建议配。
3. 用户只要「网页 / 公众号 / B 站带字幕」时，明确告诉他这些零配置、零费用，不用装 Docker，也不用填任何密钥，直接进第三步跑通即可。

**第二步：语音识别二选一 + 小白科普**

只要涉及无字幕视频、抖音无文案视频或本地音视频，必须先用大白话对比两种方案让用户自己选，不要擅自替用户装某一种：

- **本地免费语音模型**：完全免费，音频不上传、更隐私；但首次要下载几百 MB~2 GB 的模型占硬盘，没有独立显卡时转长视频较慢、比较吃电脑性能，识别准确率通常略逊于云端，而且重启电脑后需要手动启动一次本地服务。
- **云端语音模型（如硅基流动 SiliconFlow）**：识别更准、速度极快，不占硬盘和内存，也不用开机手动维护；但音频切片会发给服务商，超过免费额度后按时长计费。申请路径：打开 siliconflow.cn 注册登录 → 进入「API 密钥」页面新建 Key → 由用户自己按后文安全规范填入 `~/.config/clip-distill/.env` 的 `ASR_API_KEY`。
- 讲完对比后只问一句「你更想用哪一种？」；用户拿不准时，可以建议先用云端免费额度体验短内容，之后再按需换成本地。

**第三步：按目标一次配齐并实测通过，只给自然语言示范**

1. 按第一步用户选定的范围，把项目本体、FFmpeg、选定的语音方案、DTK、思源等一次配齐，不要只装一半就收尾。
2. 用用户真实想抓的内容（用户没给链接时，用一篇公开文章）实际跑通一条，确认生成的文件真实存在、能打开；有覆盖缺口就如实说明，并修到能跑通。
3. 告诉用户「现在已经能做什么」，然后只用自然语言给 3~4 句使用示范，例如「帮我收这篇链接」「把我这 5 条抖音视频转成文字并总结」「总结我抖音收藏夹里的视频」「把这份链接清单批量存下来」。
4. 最后用几句话交代可定制项：提炼提示词和笔记格式（改 `templates/` 下三套模板，或直接说「以后按我这个结构整理」）、保存位置（`OUTPUT_DIR` 可指向 Obsidian 笔记库）、超长与归档习惯。参数和命令由 Agent 内部处理，不向用户罗列。

### 内部执行要点（仅 Agent 使用，不向用户复述）

1. **拉取项目（若本地还没有）**：用户只给了 GitHub 链接时，先问想装到哪个文件夹（给出默认建议路径）。检查 `git --version`：有 `git` 就执行 `git clone <仓库地址>` 并进入目录；没装 `git` 就引导用户装 `git` 或下载仓库 ZIP 解压后再进入目录。
2. **检查底座并装依赖**：确认 `uv` 可用（`uv --version`）且 Python 版本 ≥ 3.11（`python --version` 或 `uv python find 3.11`）。缺 `uv` 就安装（Windows：`powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`；macOS/Linux：`curl -LsSf https://astral.sh/uv/install.sh | sh`），Windows 装完重开终端；缺 Python 3.11+ 先执行 `uv python install 3.11`。然后进入项目目录执行 `uv sync`；Windows 下若遇到 TLS 断连（`unexpected-eof`、`tls handshake eof`、`error sending request`），自动改用 `uv sync --system-certs` 重试，仍失败换国内镜像重试（PowerShell：`$env:UV_DEFAULT_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple"; uv sync`）。两条补救各试一次仍不行就停下，转 `docs/TROUBLESHOOTING.md` 的 [`install_failed`](docs/TROUBLESHOOTING.md#install_failed)。
3. **体检并跑通第一篇免费笔记**：执行 `clip-distill doctor --json`（源码方式前加 `uv run`），确认 `ok` 为 `true` 且 `ready_modes` 含 `free_web`。接着带用户跑通第一篇笔记：如果用户还没给链接，主动问「发我一篇你想收藏的公开文章，或者我先拿 `https://example.com` 帮你试跑一遍」，执行 `clip-distill fetch <url> --free --save --json`，成功后用大白话告诉用户标题和存到哪个文件夹（内部看 `saved_path`，不要向用户念字段名）、怎么打开。这一步零密钥、零费用，不要提前要任何 Key 或 Cookie。
4. **按用户勾选安全配置密钥**：只针对用户选定的项，逐项讲清「用来干嘛、去哪获取、要不要花钱」，然后严格按后文「密钥与隐私数据公认安全规范」引导用户配置。用户填好后只跑 `clip-distill doctor --json` 验活，并用大白话转述结果（「语音转文字和抖音已经可用了」），不要念 `checks`、`ready_modes` 等字段。
5. **确认提炼方式**：主动问一句——如果当前 Agent 模型便宜，说明「单篇内容我可以直接按模板帮你提炼，不用多配大模型 Key」；如果当前模型较贵，或用户以后要一次批量处理很多篇，询问是否愿意单独配一个便宜的外部 LLM（如 DeepSeek，`LLM_API_BASE`、`LLM_API_KEY`、`LLM_MODEL`），同样走安全配置路径，未经同意不配也不调用。
6. **思源推送**（用户选了才做）：配思源地址、Token 和笔记本 ID（`SIYUAN_API_URL`、`SIYUAN_TOKEN`、`SIYUAN_NOTEBOOK_ID`），按后文落库规则推送。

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
  - **零门槛建档（允许 Agent 代建）**：允许 Agent 代建 `~/.config/clip-distill/` 目录，并把仓库里的空白模板 `.env.example` 复制成 `~/.config/clip-distill/.env`，再用系统编辑器打开（如 `notepad` / `open -e`），用户只需对着模板填值并保存，避免 Windows 下手动新建点文件踩坑。Agent 只复制空白模板，**绝不读取、写入或回显任何真实密钥值**；如果用户已自行建好该文件，则不要覆盖。
  - Agent 告诉用户要填的变量名和对应说明（不要索取值），用户填好保存后回一句「填好了」。
  - 随后 Agent 只跑 `clip-distill doctor --json` 验活，不读、不打印该文件；看到对应 `check` 变 `ok`、`ready_modes` 多出能力后，用大白话告诉用户「已经生效」。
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

## JSON 结果怎么读（仅 Agent 内部使用）

> 以下字段只用于 Agent 内部执行与排障，严禁原样或转成英文枚举念给用户；对外一律按上文「对用户表达红线」用大白话汇报。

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
- **抖音：DTK 是唯一稳定方案（必配），无文案时再配本地免费或云端 ASR**。用户发来抖音链接但还没配 DTK 时，Agent **不要**拿 `yt-dlp` 去试（抖音提取器已彻底移除 yt-dlp 回退，只走 DTK），直接走 [`docs/dtk-setup.md`](docs/dtk-setup.md) 一步步引导搭建：启动 DTK v5 服务（Docker 优先，Windows 数据目录放 D 盘）→ 初始化管理员 → 签发 Key → 导入小号 Cookie / 身份池 → 需要时配置 Chrome/154 UA → 用 `/api/v1/douyin/trending` 自检。
- DTK v5 接入：把服务根地址（或自定义完整接口路径）填进 `DTK_API_URL`，Key 填进 `DTK_API_KEY`（推荐放工作区外 `~/.config/clip-distill/.env`），再跑 `clip-distill doctor --json`，看到 `dtk_api_url` 为 `ok` 且 `ready_modes` 含 `douyin_engine` 即成功。
- **抖音收藏夹（DTK 薄封装，不用浏览器爬虫）**：用 `clip-distill douyin-favorites <action> --json` 调 DTK v5 原生收藏夹接口——`collections` 列收藏夹、`bookmarks` 列收藏的视频、`collection --id <收藏夹ID>` 查单个收藏夹内容（走 `/api/v1/douyin/collection/posts`）。前提：Key 需同时具备 `douyin:read` 和 `identity:manage` 权限；v5.1.4+ 查询账号本人收藏夹需带 `--identity <身份ID>`，若已在 `~/.config/clip-distill/.env` 配了 `DTK_IDENTITY_ID` 则可省略（忘了身份 ID 可通过 `GET /api/v1/admin/identities` 查询，需管理员会话或管理权限）。命令已默认带 `wait=30` 并动态延长超时，遇 202 会明确报错而不是假成功；分页或加长等待用 `--params '{"count": 20, "wait": 60}'` 透传。拿到视频清单后再交给 `fetch` / `batch` 采集与总结；对用户只报结果，不念命令。
- **收藏夹视频详情 404 兜底**：若收藏夹里某条视频走 `fetch` 调 `/douyin/video` 返回 404 或详情为空，但收藏夹清单条目已自带 `media.video.urls` 直链，Agent 可带 `Referer: https://www.douyin.com/` 将视频下载到本地临时文件，再调用 `clip-distill fetch <本地文件> --save --json` 走本地音视频转录兜底，完成后及时清理临时文件。
- 真实排障要点：`401 UNAUTHENTICATED` 可能是实例未初始化管理员；`IDENTITY_POOL_EXHAUSTED` 在没有 browser profile 时不会 10 秒后自动恢复；`INVALID_PARAM`（drift）是 UA 超过 Chrome/154，导入时直接用 Chrome/154；Chrome v20 App-Bound 无法外部解密、不可复制 Chrome Profile 目录。先查 [`dtk_unreachable`](docs/TROUBLESHOOTING.md#dtk_unreachable)、[`e_douyin_403`](docs/TROUBLESHOOTING.md#e_douyin_403) 和 [`docs/dtk-setup.md`](docs/dtk-setup.md)。
- 配好 DTK（无文案时再配好本地免费或云端 ASR）后，单条抖音直接 `clip-distill fetch <url> --save --json`。使用本地免费 ASR 时 `--free` 也会放行且不计费；使用云端 ASR 时不要先跑 `--free` 去撞 `E_PAID_BLOCKED`。DTK 返回的真实错误会直接透出，不要再试 `yt-dlp`；遇到 403 不要连续重抓。
- DTK 没启动、地址填错、Docker Desktop 没开、本机代理拦截，都会表现成接口不可用或解析失败；先跑 `clip-distill doctor --json`，再按排障手册处理。

## 数据去向（如实告知用户）

- 本地完成：网页与公众号正文抓取、字幕下载、Markdown 写入与去重；把 `ASR_API_BASE` 指向本机时，语音识别也完全在本机完成，音频不上传。
- 云端发生：使用云端语音识别时，音频分片发到用户配置的 ASR 服务商；开启提炼时，原文发到用户配置的 LLM 服务商；推送时，笔记发到用户自己的思源地址。
- 本项目没有中转服务器，也不收集遥测。`cookies.txt` 只在本机使用，不要上传、不要提交到 Git。
- 敏感内容建议只走 `--free` 存原文。

## 边界

- 不做付费墙、会员内容、登录限制的绕过；用户本人有权限时用他自己的 cookie。
- 不承诺所有视频零配置可用；没字幕的视频必须有可用的语音识别服务（本地免费模型，或云端 ASR 密钥）。
- B 站公开视频不需要 cookie；会员内容、收藏夹、抖音登录态需要。优先用**小号**导出 `cookies.txt`，在工作区外密钥文件里写 `YTDLP_COOKIES_FILE=./cookies.txt`，不要依赖直接读浏览器数据库。Windows 上 `YTDLP_COOKIES_FROM_BROWSER` 保持留空（设成 `chrome` 必报锁库）；Chrome v20 的 App-Bound 加密无法外部解密，严禁复制或指向 Chrome Profile 目录。处理见 [`e_cookie_locked`](docs/TROUBLESHOOTING.md#e_cookie_locked)。
