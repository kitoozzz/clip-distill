# 排障手册

本手册同时给人看，也给 AI Agent 看。命令返回 `error_code` 时，直接跳到同名章节；章节标题就是锚点，例如 [`#e_ffmpeg_missing`](#e_ffmpeg_missing)。

**先做这两件事**

1. 跑 `clip-distill doctor --json`，看 `ok` 和 `ready_modes`：基础免费可用时 `ok` 为 `true`，缺什么会写在 `checks` 里，每条都带 `fix_hint`。
2. 命令失败时看返回 JSON 的 `error_code`（大写常量，如 `E_FFMPEG_MISSING`），再查下面同名的小写章节。

**返回结构**

成功：

```json
{
  "ok": true,
  "mode": "free",
  "preview": false,
  "count": 1,
  "results": [
    {
      "source_key": "web:abc123",
      "platform": "web",
      "title": "文章标题",
      "coverage": "full",
      "partial": false,
      "saved_path": "notes/文章标题.md"
    }
  ]
}
```

失败：

```json
{
  "ok": false,
  "error_code": "E_ASR_KEY_MISSING",
  "message": "未配置 ASR_API_KEY，无法执行云端语音转录",
  "saved_artifacts": ["notes/示例.md"],
  "next_step": "在 ~/.config/clip-distill/.env 中填入 ASR_API_KEY，或改用本地免费语音服务 / 带字幕内容",
  "help_ref": "docs/TROUBLESHOOTING.md#e_asr_key_missing"
}
```

- `error_code`：失败原因，成功时为 `null`。
- `saved_artifacts`：失败前已经保住的文件路径。
- `next_step`：程序给你的下一步建议。
- `coverage`：`full`（完整）/ `preview`（只预览了开头）/ `audio_only`（字幕或转录，没看画面）/ `partial`（有缺口）/ `failed`（没有正文）。
- `partial`：是否部分成功；预览模式也会标成 `true`，所以正式笔记不要拿预览结果直接当全文。
- `missing_reason`：缺块原因，`partial` 时看这一项。

记住一条底线：**只要成功结果里的 `saved_path`、或失败结果里的 `saved_artifacts` 不为空，内容就已经在本地，重跑不会白干**。采集结果有缓存，重跑会复用，不会重复花钱。

**错误码索引**

| 错误码 | 一句话现象 | 是否丢数据 |
| --- | --- | --- |
| [`E_FFMPEG_MISSING`](#e_ffmpeg_missing) | 找不到 ffmpeg，无法抽音频 | 不丢，转录还没开始 |
| [`E_ASR_KEY_MISSING`](#e_asr_key_missing) | 视频没字幕，语音识别不可用（云端缺 Key 或本地语音服务未启动） | 不丢，元信息已拿到 |
| [`E_LLM_KEY_MISSING`](#e_llm_key_missing) | 要自动提炼，但没配大模型密钥 | 不丢，原文已缓存 |
| [`E_COOKIE_LOCKED`](#e_cookie_locked) | Windows 上 Chrome 开着，读不到 cookie | 不丢，抓取还没开始 |
| [`E_COOKIE_INVALID`](#e_cookie_invalid) | cookie 过期、失效或不完整 | 不丢，元信息可能已拿到 |
| [`E_DOUYIN_403`](#e_douyin_403) | 抖音媒体地址返回 403 | 不丢，元信息已拿到 |
| [`E_WECHAT_BLOCKED`](#e_wechat_blocked) | 公众号提示环境异常、频繁或已删除 | 不丢，没有产生半成品 |
| [`E_NO_MEDIA`](#e_no_media) | 链接里找不到音轨或视频流 | 不丢，元信息已拿到 |
| [`E_PARTIAL_CONTENT`](#e_partial_content) | 只抓到一部分正文或字幕 | 不丢，已抓部分全部保存 |
| [`E_SIYUAN_OFFLINE`](#e_siyuan_offline) | 连不上思源笔记 | 不丢，本地 Markdown 已在 |
| [`E_PAID_BLOCKED`](#e_paid_blocked) | 免费模式拦住了需要云端付费转录的内容（本地免费 ASR 不受影响） | 不丢，零费用 |
| [`E_UNSUPPORTED_TARGET`](#e_unsupported_target) | 链接或文件类型不支持 | 不丢，什么都没做 |

**安装、网络与服务连通高频问题索引**（不是错误码，同样按「为什么 / 已保住什么 / 3 步解决」组织）

| 现象 | 章节 |
| --- | --- |
| 装不上：缺 `uv`、Python < 3.11、Windows 下 `uv sync` 报 TLS `unexpected-eof` | [`install_failed`](#install_failed) |
| 开了梯子连不上本机思源 / DTK，或提示缺 `PySocks` | [`local_proxy`](#local_proxy) |
| 401 / 402、密钥不生效、余额不足、`.env` 放错目录 | [`key_invalid`](#key_invalid) |
| DTK 服务未启动或不可达，或不确定要不要配 DTK | [`dtk_unreachable`](#dtk_unreachable) |

---

## e_ffmpeg_missing

**为什么会出现**

需要把视频或本地音频抽成适合上传的音频片段时，程序会调用 `ffmpeg`。系统里没装，或者装了但没进 `PATH`，就会报这个错。常见于 Windows 首次安装、macOS 用 Homebrew 装完没重开终端。

**已保住什么（是否丢数据）**

不丢。这时还没有上传任何音频，`--preview` 拿到的标题、时长、简介都在；已采集过的内容仍在本地缓存里，重跑会直接复用。

**3 步解决法**

1. 跑 `clip-distill doctor --json`，看 `checks` 里 `ffmpeg` 的 `status` 是不是 `missing`。
2. 安装：Windows 执行 `winget install Gyan.FFmpeg`；macOS 执行 `brew install ffmpeg`；Ubuntu 执行 `sudo apt install ffmpeg`。
3. 关掉终端再开一个新的，执行 `ffmpeg -version` 能打印版本号即成功，然后重跑原来的命令。

---

## e_asr_key_missing

**为什么会出现**

视频本身没有字幕（B 站没有 UP 主字幕也没有 AI 字幕、抖音视频没有文案、本地视频文件），需要语音识别，但当前语音识别服务不可用。分两种情况：

- **云端 ASR**：`ASR_API_BASE` 指向云端服务商（默认 `https://api.siliconflow.cn/v1`），但 `.env` 里没有配置 `ASR_API_KEY`（或 Key 被 `--free` 清空）。没加 `--free` 时走到这里；加了 `--free` 会被免费硬闸提前拦下，报 [`e_paid_blocked`](#e_paid_blocked)。
- **本地免费 ASR**：`ASR_API_BASE` 指向本机回环地址（如 `http://127.0.0.1:9000/v1`，免 Key），但本机语音服务没有启动或端口不对，会报「本地语音识别调用失败」，错误码同样是 `E_ASR_KEY_MISSING`。重启电脑后本地服务不会自动启动，最常见。

**已保住什么（是否丢数据）**

不丢。标题、作者、时长、简介已经拿到并返回；音频只是没有被转写，你的密钥额度也没被动过。之后把语音服务修好重跑，前面的采集结果会复用。

**3 步解决法**

1. 先确认这条内容真的没有字幕：`clip-distill fetch <url> --preview --json` 看返回里有没有可用字幕；有字幕就不需要转录。
2. 按你选的语音方案修复：
   - **本地免费 ASR**：启动本机语音服务（重启电脑后需重新启动），确认 `ASR_API_BASE` 的端口一致，并验证服务存活：PowerShell 执行 `curl.exe -sS http://127.0.0.1:<端口>/v1/models`（或 `/health`），有响应即可。本地免费语音识别**不受 `--free` 限制、不计付费**。
   - **云端 ASR**：在工作区外 `~/.config/clip-distill/.env`（或项目 `.env`）里填 `ASR_API_KEY`（以及服务商地址 `ASR_API_BASE`、模型 `ASR_MODEL`），然后跑 `clip-distill doctor --json`，确认 `ready_modes` 里出现 `asr_transcribe`。
3. 不想配任何语音服务就换路线：`clip-distill fetch <url> --free --prompt` 导出原文与提炼指令，或自己把视频里的内容整理进来。两种方案都跑不通时，`clip-distill doctor --json` 里 `asr_api_key` 的 `detail` 与 `fix_hint` 会指明是缺 Key 还是本地服务未启动。

---

## e_llm_key_missing

**为什么会出现**

你要求自动提炼成结构化笔记，但 `.env` 里没有配置 `LLM_API_KEY`。采集和提炼是两步，这一步只影响提炼，不影响已经把原文抓下来。

**已保住什么（是否丢数据）**

不丢。原文、字幕或转录稿已经保存在本地缓存和 Markdown 里：成功结果看 `saved_path`，失败结果看 `saved_artifacts`。补上密钥后只需要重新提炼，不需要重新抓取，也不会再花一次转写费用。

**3 步解决法**

1. 如果只是想存原文：改用 `clip-distill fetch <url> --free --save --json`，跳过提炼。
2. 想用自己已有的 AI：改用 `clip-distill fetch <url> --free --prompt`，把导出的原文和指令粘到网页版 ChatGPT / Claude。
3. 想全自动：在工作区外 `~/.config/clip-distill/.env`（或项目 `.env`）填 `LLM_API_KEY`（可选 `LLM_API_BASE`、`LLM_MODEL`），跑 `clip-distill doctor --json` 确认 `ready_modes` 里有 `llm_distill` 后重跑批量提炼。

---

## e_cookie_locked

**为什么会出现**

这是 Windows 上最常见的一个坑。配置了 `YTDLP_COOKIES_FROM_BROWSER=chrome`（或 edge 等）时，程序 / `yt-dlp` 要直接读取或复制浏览器 cookie 数据库，而 Chrome 运行时会把 `...\Network\Cookies` 独占锁住，Windows 上**必报锁库**，典型报错是 `Could not copy Chrome cookie database`。此外 Chrome v20 引入 App-Bound 加密，cookie 无法从外部解密，复制整个 Chrome Profile 目录也拿不到登录态。读不到登录态就抓不了需要登录的页面或视频。如果只是 B 站公开视频，通常不需要 cookie，可以直接跳过本节。

**已保住什么（是否丢数据）**

不丢。这时抓取还没真正开始，没有产生半截文件；已经成功采集过的内容都在缓存里。你的浏览器登录状态也没有被改动。

**3 步解决法**

1. 不再折腾读浏览器库：不需要反复退出浏览器，也不要复制 Chrome Profile 目录（Chrome v20 的 App-Bound 加密无法外部解密，复制目录同样无效）。
2. 用**小号**导出 `cookies.txt`：装扩展 **Get cookies.txt LOCALLY**，登录目标站点后在页面点扩展的 Export，得到 Netscape 格式文件；打开检查 `expires_at` 是否过期。cookie 等同于登录凭证，只放本机，不要提交到 Git，也不要发给别人。
3. 改用文件：在工作区外 `~/.config/clip-distill/.env`（或项目 `.env`）写 `YTDLP_COOKIES_FILE=./cookies.txt`，把 `YTDLP_COOKIES_FROM_BROWSER` **留空**（Windows 上填 `chrome` 必报锁库；文件优先，两者别同时配），然后重跑原命令，并用 `clip-distill doctor --json` 确认 `ytdlp_cookies_file` 状态是 `ok`。抖音 DTK 的 Cookie 导入另见 [`docs/dtk-setup.md`](dtk-setup.md)。

---

## e_cookie_invalid

**为什么会出现**

`cookies.txt` 过期、格式不对、路径填错，或者导出时缺了关键项。常见原因：导出后过了很久、在未登录状态下导出、只导了部分域名、手动编辑过文件、`YTDLP_COOKIES_FILE` 指向的文件不存在。表现是请求被重定向到登录页，或接口返回未登录。

**已保住什么（是否丢数据）**

不丢。失败发生在鉴权阶段，没有覆盖任何已有文件；能公开拿到的元信息可能已经返回，`saved_artifacts` 为空则说明还没进入保存环节。

**3 步解决法**

1. 在浏览器里打开目标页面，确认当前账号仍是登录状态，能正常看到内容。
2. 重新导出一次 `cookies.txt`（用 Get cookies.txt LOCALLY，选当前站点），覆盖旧文件，注意必须是 Netscape 格式，第一行通常是 `# Netscape HTTP Cookie File`；同时确认 `.env` 的 `YTDLP_COOKIES_FILE` 指向的路径真实存在。
3. 重跑原命令，`clip-distill doctor --json` 里 `ytdlp_cookies_file` 应为 `ok`。仍失败就清空 cookie 配置试公开路径，或用 `--preview` 确认这条内容是否本来就要求登录。

---

## e_douyin_403

**为什么会出现**

抖音的媒体 CDN 有防盗链，下载时必须带正确的 `Referer` 和 `User-Agent`；接口侧还有风控，短时间多次请求、IP 异常、cookie 缺失都会返回 403。若走 DTK，返回 401/403 还可能是管理员未初始化（`401 UNAUTHENTICATED`）、`DTK_API_KEY` 无效/过期或权限范围不足（`403 FORBIDDEN_SCOPE`，如 Key 缺 `douyin:read`，或查收藏夹带 `--identity` 时缺 `identity:manage`）。抖音风控严，**DTK 是唯一稳定方案**；抖音提取器已彻底移除 `yt-dlp` 回退，没配 DTK 时会直接报错引导搭建，不要再用 `yt-dlp` 直试或连续重抓。

**已保住什么（是否丢数据）**

不丢。标题、作者、时长、文案这类元信息通常已经拿到；媒体没有下载成功，所以没有上传音频、没有产生转写费用。

**3 步解决法**

1. 先别重试，确认采集通道：如果已配 DTK，先请求 `/api/v1/douyin/trending` 自检服务是否正常；返回 `401 UNAUTHENTICATED` 时去 DTK 后台确认管理员已初始化、Key 有效；返回 `403 FORBIDDEN_SCOPE` 时检查 Key 权限——抓公开视频需 `douyin:read`，查本人收藏夹带 `--identity` 还必须同时具备 `identity:manage`，步骤见 [`docs/dtk-setup.md`](dtk-setup.md)。
2. 还没配 DTK 时，不要拿 `yt-dlp` 白试：抖音只走 DTK，直接按 [`docs/dtk-setup.md`](dtk-setup.md) 搭好 DTK v5，并导入**小号** Cookie 或开启 browser profile；导入/切换 UA 一律用 **Chrome/154**（超过 Chrome/154 会触发 `INVALID_PARAM` / drift 校验）。Windows 上 `YTDLP_COOKIES_FROM_BROWSER` 留空，改用 `YTDLP_COOKIES_FILE`；Chrome v20 App-Bound 无法外部解密，不要复制 Chrome Profile 目录。
3. 若仍 403：确认身份池没有耗尽（`IDENTITY_POOL_EXHAUSTED` 在没有 browser profile 时不会 10 秒后自动恢复，需补小号 Cookie 或开启 browser profile）、确认 Cookie 未过期（看 `expires_at`）、放慢频率并单条重试；也可先把视频下载到本地，再用本地文件模式采集。

---

## e_wechat_blocked

**为什么会出现**

公众号返回的是「环境异常」「访问过于频繁」「该内容已被发布者删除」「此内容因违规无法查看」这类提示页，而不是正文。多因短时间内访问太多、IP 被风控、文章已删除或仅部分可见。

**已保住什么（是否丢数据）**

不丢。程序识别到的是提示页，不会把提示文字当成正文写进笔记，所以不会产生一篇垃圾笔记。已经保存过的其他文章不受影响。

**3 步解决法**

1. 用浏览器打开同一链接，确认文章本身还能不能看：显示删除或违规就是内容没了，放弃即可。
2. 能看但程序被拦：等几分钟、换网络（如手机热点）再重跑，别连续刷。
3. 仍被拦就手动兜底：浏览器里全选复制正文，存成 `.md`，再走 `clip-distill push <md> --dir "<目录>" --json` 入库。

---

## e_no_media

**为什么会出现**

链接能打开，但里面没有可下载的音轨或视频流。典型情况：抖音图文作品（只有图片和文案）、纯图片帖、直播已结束且回放失效、页面需要登录才给媒体地址、播放器是特殊加密格式。

**已保住什么（是否丢数据）**

不丢。能读到的标题、作者、文案、简介都会返回；不会留下空文件，也不会把「未获取到正文」当成内容写进笔记。

**3 步解决法**

1. 判断内容类型：公众号或博客的图文，改用网页正文模式采集（`--free --save`）；抖音图文作品没有音轨，能拿多少文案算多少，剩下的手动补。
2. 如果是视频但拿不到流：带上登录态 cookie 重跑（见 [`e_cookie_locked`](#e_cookie_locked)），或先手动把视频下载到本地。
3. 本地已有文件时用本地文件模式采集：`clip-distill fetch <本地文件路径> --save --json`（需要可用的语音识别服务：本地免费 ASR 可加 `--free` 且免 Key；云端 ASR 需配 `ASR_API_KEY` 且不能加 `--free`）。

---

## e_partial_content

**为什么会出现**

抓到了内容，但不完整。常见原因：网页懒加载只渲染了首屏、字幕只下到一部分、长视频转写时有分段失败、接口分页只返回了前几页、付费文章只露出试读部分。

**已保住什么（是否丢数据）**

不丢。已抓到的部分全部放在返回的 `text` 里；用了 `--save` 还会落盘，`saved_path` 指向这份不完整的笔记，`coverage` 为 `partial`、`partial` 为 `true`，`missing_reason` 写明缺了什么。程序不会用猜测补齐缺失内容。

**3 步解决法**

1. 看返回的 `coverage` 和 `missing_reason`，确认缺的是开头、中段还是结尾。
2. 针对原因补抓：懒加载页面带上 cookie 重试、长视频重跑让失败分段重传、分页内容换用列表页链接。
3. 缺口补不上就如实标注：在笔记开头写「覆盖缺口：缺少 XX 部分」，只总结已读到的内容，绝不脑补。

---

## e_siyuan_offline

**为什么会出现**

推送是可选插件，需要本机或局域网里的思源笔记在运行。连不上通常是：思源没启动、端口不是默认的 6806、`SIYUAN_API_URL` 写错、`SIYUAN_TOKEN` 不对、`SIYUAN_NOTEBOOK_ID` 不存在。

**已保住什么（是否丢数据）**

不丢。Markdown 已经先写到本地（`OUTPUT_DIR`），推送只是复制一份进思源。推送失败不影响本地笔记，重推也不会重复建文档（按 `source_key` 查重）。

**3 步解决法**

1. 打开思源笔记，确认「设置 → 关于」里的 API 地址和端口，本机默认是 `http://127.0.0.1:6806`。
2. 在工作区外 `~/.config/clip-distill/.env`（或项目 `.env`）里核对 `SIYUAN_API_URL`、`SIYUAN_TOKEN`（思源「设置 → 关于 → API token」）、`SIYUAN_NOTEBOOK_ID` 三项，跑 `clip-distill doctor --json`，确认 `checks` 里 `siyuan_token` 和 `siyuan_api` 都是 `ok`。
3. 重跑 `clip-distill push <md> --dir "<目录>" --json`；JSON 里 `result` 是 `skipped` 说明这篇早就推过了，不用重复推。

---

## e_paid_blocked

**为什么会出现**

你用了 `--free`，而这条内容必须走**云端**语音转录（视频没有字幕、没有文案、也不是本地已有字幕的文件）。`--free` 是硬闸：它会在调用任何云端付费服务之前主动停下，所以不是密钥配错，是当前模式不允许花钱。注意：**把 `ASR_API_BASE` 指向本机免费语音服务时不受 `--free` 拦截，也不计入付费服务**。

**已保住什么（是否丢数据）**

不丢，而且一分钱没花。标题、作者、时长、简介等元信息已经拿到；音频没有上传，ASR 额度没有被动过；如果之前转过这条音频，缓存命中的转录稿仍会直接复用。

**3 步解决法**

1. 先确认真的需要转录：`clip-distill fetch <url> --preview --json` 看有没有字幕或文案；有的话直接 `--free --save` 就能存。
2. 想用自己已有的 AI：执行 `clip-distill fetch <url> --free --prompt`，把原文和指令复制到网页版 ChatGPT / Claude，全程零密钥。
3. 想免费转写：改用**本地免费语音识别**——把 `~/.config/clip-distill/.env` 里的 `ASR_API_BASE` 指向本机语音服务（如 `http://127.0.0.1:9000/v1`，无需 `ASR_API_KEY`），启动本地服务后重跑 `--free --save` 即可；若你明确同意付费云端转录，才去掉 `--free` 并填 `ASR_API_KEY`，用 `clip-distill doctor --json` 确认 `ready_modes` 里有 `asr_transcribe` 再跑 `clip-distill fetch <url> --save --json`。

---

## e_unsupported_target

**为什么会出现**

传进来的东西不是本工具能处理的类型：不是 `http(s)` 链接、不是支持平台的页面、不是常见的本地音视频文件，或者是直播流、网盘分享页、需要特殊客户端的私有协议。

**已保住什么（是否丢数据）**

不丢。程序在解析阶段就退出，没有下载、没有写文件、没有调用任何付费接口。

**3 步解决法**

1. 确认链接能直接在浏览器里打开，并且是文章页或视频页，而不是分享跳转页、列表页、直播页。
2. 用 `clip-distill fetch <url> --preview --json` 试探，能返回标题就说明平台被支持。
3. 仍不支持就把内容落地成本地文件再采：视频或音频下载到本地后用本地文件模式，文字内容手动保存成 `.md` 后推送。

---

## 安装、网络与服务连通高频问题

这一板块不是错误码，但同样按「为什么会出现 / 已保住什么 / 3 步解决法」组织，覆盖安装、代理、密钥和 DTK 四类最常见卡点。

---

## install_failed

**为什么会出现**

安装阶段还没进入抓取，最容易卡在三处：

1. 没装 `uv`，或装了但当前终端找不到 `uv`（PATH 没刷新、没重开终端）。
2. Python 版本低于 3.11（项目要求 `>=3.11`，`doctor` 会报 `python_version` 缺失，`error_code` 为 `E_PYTHON_VERSION`）。
3. Windows 下 `uv sync` 遇到 TLS 断连，典型报错是 `unexpected-eof`、`tls handshake eof`、`error sending request`。常见于公司网络或代理做 TLS 拦截、系统根证书不被 uv 内置证书信任、或到 PyPI 线路不稳定。

**已保住什么（是否丢数据）**

不丢任何东西。这时还没开始采集，也没调用任何付费接口；`.env`、`notes/` 和已有缓存都不会被改动。最多只是虚拟环境没装成功，修好后重跑 `uv sync` 即可。

**3 步解决法**

1. 先补齐底座：执行 `uv --version` 确认 `uv` 可用，没有就按系统安装（Windows：`powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`；macOS/Linux：`curl -LsSf https://astral.sh/uv/install.sh | sh`，装完重开终端）。再执行 `python --version`（或 `uv python find 3.11`），低于 3.11 就先跑 `uv python install 3.11`。
   - **装完 `uv` 但没重开终端、当前窗口仍提示找不到 `uv`**：Windows 安装脚本默认把 `uv.exe` 放到 `%USERPROFILE%\.local\bin\uv.exe`，不用重开终端也能用完整路径兜底：
     ```powershell
     & "$env:USERPROFILE\.local\bin\uv.exe" --version
     & "$env:USERPROFILE\.local\bin\uv.exe" sync
     & "$env:USERPROFILE\.local\bin\uv.exe" run clip-distill doctor --json
     ```
     或者只给当前 PowerShell 窗口补 PATH（关窗口失效，但立刻可用）：
     ```powershell
     $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
     uv --version
     ```
     macOS / Linux 同理，可先用 `~/.local/bin/uv`（或 `~/.cargo/bin/uv`）完整路径执行；仍找不到就重开终端或检查安装脚本输出里提示的实际路径。
2. Windows 遇到 TLS 断连先换证书信任方式：在项目目录执行 `uv sync --system-certs` 重试。仍失败再换国内镜像：PowerShell 执行 `$env:UV_DEFAULT_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple"; uv sync`（或 `uv sync --default-index https://pypi.tuna.tsinghua.edu.cn/simple`；macOS/Linux 用 `export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple`）。还不行就检查系统时间是否准确、暂时关掉会做 TLS 拦截的代理或安全软件，或换网络（如手机热点）。
3. 干净重建并体检：确认路径无误后删除项目下的 `.venv`（只删虚拟环境，不动 `.env` 和 `notes/`），重新 `uv sync`，再跑 `uv run clip-distill doctor --json`，确认 `python_version` 和 `output_dir` 都是 `ok`、`ok` 为 `true`。

---

## local_proxy

**为什么会出现**

本机思源（默认 `http://127.0.0.1:6806`）、本机 DTK（v5 默认 `http://127.0.0.1:8000`，v4 常见 `8080`）和本机语音服务（如 `http://127.0.0.1:9000/v1`）走的都是本机回环地址。开着梯子或系统代理时，`HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY` 可能把发往 `127.0.0.1` 的请求也塞进代理，表现成连接超时、502，或 `doctor` 里 `siyuan_api` 连接失败、DTK 解析超时，但浏览器直接打开却正常。

另一种常见现象是配置了 `socks5://` 代理后，`urllib3` / `yt-dlp` 报缺少 `PySocks`（或 `Missing dependencies: PySocks`）；`httpx` 走 SOCKS 代理则需要 `socksio`。这不是密钥问题，也不是思源或 DTK 坏了。

**已保住什么（是否丢数据）**

不丢。本地 Markdown、缓存和已抓原文都在；失败发生在连接阶段，没有上传音频、没有产生转写或提炼费用，也不会覆盖已有文件。

**3 步解决法**

1. 先确认是不是代理：暂时关闭梯子或系统代理后重跑 `clip-distill doctor --json`，看 `siyuan_api` 是否恢复 `ok`、DTK 解析是否恢复；如果恢复，就按下一步让本地地址绕过代理。
2. 让本机地址不走代理：在当前终端设置（Windows PowerShell）`$env:NO_PROXY="127.0.0.1,localhost"; $env:no_proxy="127.0.0.1,localhost"` 后重跑原命令；需要长期生效就写进系统环境变量并重开终端。抓公开外网内容仍需代理时，可以保留 `HTTP_PROXY` / `HTTPS_PROXY`，只要把 `127.0.0.1,localhost` 加进 `NO_PROXY` 即可。
3. 确实要用 SOCKS 代理时，二选一：① 把代理切成 HTTP 代理，或对本地服务直接不用代理（推荐，最省事）；② 在项目虚拟环境里补依赖：`uv pip install PySocks socksio`，装完重跑 `clip-distill doctor --json`。若只是连本机思源或 DTK，优先用第 2 步，不必装 SOCKS 相关依赖。

---

## key_invalid

**为什么会出现**

- 服务商返回 **401**：Key 无效、被撤销、复制不完整、权限范围不对，或填错了变量（比如把 LLM 的 Key 填进了 `ASR_API_KEY`）。
- 服务商返回 **402**：账户余额不足、免费额度用尽或未开通对应服务。
- **`.env` 放错目录**：程序从当前运行目录往上找 `.env`，放到了子目录、桌面或用户目录下就读不到；另外真实环境变量优先级高于 `.env`（`override=False`），系统里残留的旧变量会盖掉刚改的新值。
- **Key 带引号或空格**：从网页复制时带入引号、首尾空格、换行、中文标点，或写成 `export ASR_API_KEY=...`。
- 思源侧则可能是 token 过期或复制错，`doctor` 里 `siyuan_api` 显示有响应但返回 HTTP 4xx。

**已保住什么（是否丢数据）**

不丢。原文、字幕、缓存和本地 Markdown 都还在；401/402 发生在鉴权或计费入口，不会覆盖已有笔记，也不会产生半成品文件。修好配置后通常只需重跑提炼或推送，不必重新抓取。

**3 步解决法**

1. 先分清类型：401/403 查 Key 是否完整、是否启用、变量有没有填错；402 去服务商后台查余额、免费额度和账单；思源看 `doctor` 里 `siyuan_api` 的 HTTP 状态码。
2. 核对 `.env` 位置与格式：推荐放在工作区外 `~/.config/clip-distill/.env`（Windows 为 `%USERPROFILE%\.config\clip-distill\.env`），也可放在项目根目录（与 `pyproject.toml` 同级）；两处都读，工作区文件优先于用户级文件，真实环境变量优先级最高。一行一个变量，例如 `ASR_API_KEY=sk-xxx`，**不要加引号、不要留空格、不要写 `export`**；改完保存。不要读取或打印 `.env` 原文，也不要写进全局系统环境变量（禁止 `setx`）。
3. 跑 `clip-distill doctor --json`，确认对应检查（`asr_api_key` / `llm_api_key` / `siyuan_token`）变成 `ok`。若仍报 401/402，换一个新建 Key 或充值后再试；思源则回「设置 → 关于 → API token」重新复制。

---

## dtk_unreachable

**为什么会出现**

先分清**要不要 DTK**：抓公开网页、公众号、B 站带字幕视频是零 Docker、零 Key 即用的，完全不需要 DTK；**只有抖音必须配 DTK**（`doctor` 里 `dtk_api_url` 为 `missing` 不影响基础免费 `ok`；抖音提取器只走 DTK、已移除 `yt-dlp` 回退，没配 DTK 时会直接报错引导按 [`docs/dtk-setup.md`](dtk-setup.md) 搭建）。

配了 DTK v5 还不可用，按现象分几类：

- 服务根本没连上：DTK 服务没启动、Docker Desktop 没开、端口不对、`DTK_API_URL` 写错；Windows 本机代理把本地请求带走（见 [`local_proxy`](#local_proxy)）。
- **401 UNAUTHENTICATED**：可能是实例**尚未初始化管理员账号**，不一定是 Key 填错；也可能是 `DTK_API_KEY` 无效/过期。
- **IDENTITY_POOL_EXHAUSTED**：身份池为空或小号 Cookie 全部失效；**没有开启 browser profile 时不会 10 秒后自动恢复**，必须补导入有效 Cookie 或开启 browser profile。
- **INVALID_PARAM（drift）**：UA 超过 DTK 内置指纹上限 **Chrome/154**（容差不超过 2 个大版本），导入或切换 UA 时直接用 Chrome/154。
- Cookie 来源问题：Chrome v20 的 App-Bound 加密无法从外部解密，复制 Chrome Profile 目录无效；Windows 上 `YTDLP_COOKIES_FROM_BROWSER=chrome` 必报锁库，应留空并改用 `YTDLP_COOKIES_FILE`。

完整搭建与逐项自检见 [`docs/dtk-setup.md`](dtk-setup.md)，服务自检端点是 `/api/v1/douyin/trending`。

**已保住什么（是否丢数据）**

不丢。本地 Markdown 和缓存都在，抖音的标题、作者、时长等元信息通常已拿到；媒体没下载成功就不会上传音频，不会产生转写费用，也不会覆盖已有笔记。

**3 步解决法**

1. 先跑 `clip-distill doctor --json`，看 `dtk_api_url` 的 `detail` 与 `fix_hint`；再用浏览器或 `curl` 请求 `http://<你的 DTK 地址>/api/v1/douyin/trending`：返回榜单 JSON 说明服务与端口正常，问题在鉴权/Key；连接失败则查服务进程、端口和本机代理。是网页/公众号/B 站就直接 `clip-distill fetch <url> --free --save --json`，不要折腾 DTK。
2. 按 [`docs/dtk-setup.md`](dtk-setup.md) 逐项对齐 DTK v5：启动服务（Docker 优先，Windows 把 Docker 镜像/数据目录放 D 盘；也可源码运行）→ 初始化管理员 → 后台签发 Key → 把服务根地址（或自定义完整接口路径）写入 `DTK_API_URL`、Key 写入 `DTK_API_KEY`（推荐放工作区外 `~/.config/clip-distill/.env`）→ 导入**小号** Cookie（检查 `expires_at`）到身份池，或开启 DTK 自己的 browser profile → UA 用 Chrome/154；不要复制 Chrome Profile 目录。
3. 回到本项目复查：重跑 `clip-distill doctor --json` 确认 `dtk_api_url` 为 `ok` 且 `ready_modes` 含 `douyin_engine`，再抓单条公开抖音链接测试。仍报 `IDENTITY_POOL_EXHAUSTED` 就补小号 Cookie 或开启 browser profile（不要等它自动恢复）；报 `INVALID_PARAM` 就把 UA 改回 Chrome/154 后重导；报 403 按 [`e_douyin_403`](#e_douyin_403) 处理，不要连续重抓；也不要退回 `yt-dlp` 绕路（抖音已彻底移除该回退）。另外电脑重启后若 `dtk_api_url` 突然连接失败，先确认 Docker Desktop 引擎与 DTK 容器已重新启动，步骤见 [`docs/dtk-setup.md`](dtk-setup.md) 的「电脑重启后恢复 DTK 与本地语音服务」。
