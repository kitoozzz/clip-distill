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
  "next_step": "在 .env 中填入 ASR_API_KEY，或改用带字幕的分集/本地已有字幕",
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
| [`E_ASR_KEY_MISSING`](#e_asr_key_missing) | 视频没字幕，又没配语音转写密钥 | 不丢，元信息已拿到 |
| [`E_LLM_KEY_MISSING`](#e_llm_key_missing) | 要自动提炼，但没配大模型密钥 | 不丢，原文已缓存 |
| [`E_COOKIE_LOCKED`](#e_cookie_locked) | Windows 上 Chrome 开着，读不到 cookie | 不丢，抓取还没开始 |
| [`E_COOKIE_INVALID`](#e_cookie_invalid) | cookie 过期、失效或不完整 | 不丢，元信息可能已拿到 |
| [`E_DOUYIN_403`](#e_douyin_403) | 抖音媒体地址返回 403 | 不丢，元信息已拿到 |
| [`E_WECHAT_BLOCKED`](#e_wechat_blocked) | 公众号提示环境异常、频繁或已删除 | 不丢，没有产生半成品 |
| [`E_NO_MEDIA`](#e_no_media) | 链接里找不到音轨或视频流 | 不丢，元信息已拿到 |
| [`E_PARTIAL_CONTENT`](#e_partial_content) | 只抓到一部分正文或字幕 | 不丢，已抓部分全部保存 |
| [`E_SIYUAN_OFFLINE`](#e_siyuan_offline) | 连不上思源笔记 | 不丢，本地 Markdown 已在 |
| [`E_PAID_BLOCKED`](#e_paid_blocked) | 免费模式拦住了需要付费转录的内容 | 不丢，零费用 |
| [`E_UNSUPPORTED_TARGET`](#e_unsupported_target) | 链接或文件类型不支持 | 不丢，什么都没做 |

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

视频本身没有字幕（B 站没有 UP 主字幕也没有 AI 字幕、抖音视频没有文案、本地视频文件），只能走云端语音转写，但 `.env` 里没有配置 `ASR_API_KEY`。只有在没加 `--free` 时才会走到这一步；加了 `--free` 会被免费硬闸提前拦下，报的是 [`e_paid_blocked`](#e_paid_blocked)。

**已保住什么（是否丢数据）**

不丢。标题、作者、时长、简介已经拿到并返回；音频只是没有上传，你的密钥额度也没被动过。之后补上密钥重跑，前面的采集结果会复用。

**3 步解决法**

1. 先确认这条内容真的没有字幕：`clip-distill fetch <url> --preview --json` 看返回里有没有可用字幕；有字幕就不需要转录。
2. 需要转录时，在 `.env` 里填 `ASR_API_KEY`（以及服务商地址 `ASR_API_BASE`、模型 `ASR_MODEL`），然后跑 `clip-distill doctor --json`，确认 `ready_modes` 里出现 `asr_transcribe`。
3. 不想配密钥就换路线：`clip-distill fetch <url> --free --prompt` 导出原文与提炼指令，或自己把视频里的内容整理进来。

---

## e_llm_key_missing

**为什么会出现**

你要求自动提炼成结构化笔记，但 `.env` 里没有配置 `LLM_API_KEY`。采集和提炼是两步，这一步只影响提炼，不影响已经把原文抓下来。

**已保住什么（是否丢数据）**

不丢。原文、字幕或转录稿已经保存在本地缓存和 Markdown 里：成功结果看 `saved_path`，失败结果看 `saved_artifacts`。补上密钥后只需要重新提炼，不需要重新抓取，也不会再花一次转写费用。

**3 步解决法**

1. 如果只是想存原文：改用 `clip-distill fetch <url> --free --save --json`，跳过提炼。
2. 想用自己已有的 AI：改用 `clip-distill fetch <url> --free --prompt`，把导出的原文和指令粘到网页版 ChatGPT / Claude。
3. 想全自动：在 `.env` 填 `LLM_API_KEY`（可选 `LLM_API_BASE`、`LLM_MODEL`），跑 `clip-distill doctor --json` 确认 `ready_modes` 里有 `llm_distill` 后重跑批量提炼。

---

## e_cookie_locked

**为什么会出现**

这是 Windows 上最常见的一个坑。配置了 `YTDLP_COOKIES_FROM_BROWSER=chrome`（或 edge 等）时，程序要直接复制浏览器 cookie 数据库，而 Chrome 运行时会把 `...\Google\Chrome\User Data\Default\Network\Cookies` 独占锁住，复制失败，典型报错是 `Could not copy Chrome cookie database`。读不到登录态，就抓不了需要登录的页面或视频。Linux、macOS 上 Chrome 同样会加锁，只是 Windows 更严格，几乎必现。如果只是 B 站公开视频，通常不需要 cookie，可以直接跳过本节。

**已保住什么（是否丢数据）**

不丢。这时抓取还没真正开始，没有产生半截文件；已经成功采集过的内容都在缓存里。你的浏览器登录状态也没有被改动。

**3 步解决法**

1. 彻底退出浏览器：关闭所有窗口，检查右下角托盘图标，必要时在任务管理器里结束所有 `chrome.exe`（用 Edge 就结束 `msedge.exe`）。只关窗口不算退出。
2. 导出 `cookies.txt`：重新打开浏览器，装扩展 **Get cookies.txt LOCALLY**，登录目标网站（B 站、抖音、公众号后台等），在目标站点页面点扩展的 Export，得到 Netscape 格式的 `cookies.txt`，放到项目目录下。cookie 等同于登录凭证，只放本机，不要提交到 Git，也不要发给别人，用完可以退出登录使其失效。
3. 改用文件而不是读浏览器库：在 `.env` 里写 `YTDLP_COOKIES_FILE=./cookies.txt`，把 `YTDLP_COOKIES_FROM_BROWSER` 留空（文件优先，两者别同时配），然后重跑原命令，并用 `clip-distill doctor --json` 确认 `ytdlp_cookies_file` 状态是 `ok`。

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

抖音的媒体 CDN 有防盗链，下载音频或视频时必须带正确的 `Referer` 和 `User-Agent`；接口侧还有风控，短时间多次请求、IP 异常、cookie 缺失都会返回 403。抖音的接口和字段也经常变。

**已保住什么（是否丢数据）**

不丢。标题、作者、时长、文案这类元信息通常已经拿到；媒体没有下载成功，所以没有上传音频、没有产生转写费用。

**3 步解决法**

1. 先重跑一次，间隔几十秒，避免连续触发风控；确认命令是抓单条链接而不是整批并发。
2. 导出抖音登录态的 `cookies.txt`（方法见 [`e_cookie_locked`](#e_cookie_locked)），在 `.env` 写 `YTDLP_COOKIES_FILE=./cookies.txt` 后重跑。
3. 仍不行就换采集通道：配置自托管的 Douyin_TikTok_Download_API（`DTK_API_URL`，有鉴权时加 `DTK_API_KEY`），或把视频下载到本地后用本地文件模式采集。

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
3. 本地已有文件时用本地文件模式采集：`clip-distill fetch <本地文件路径> --save --json`（需要 `ASR_API_KEY`，不能加 `--free`）。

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
2. 在 `.env` 里核对 `SIYUAN_API_URL`、`SIYUAN_TOKEN`（思源「设置 → 关于 → API token」）、`SIYUAN_NOTEBOOK_ID` 三项，跑 `clip-distill doctor --json`，确认 `checks` 里 `siyuan_token` 和 `siyuan_api` 都是 `ok`。
3. 重跑 `clip-distill push <md> --dir "<目录>" --json`；JSON 里 `result` 是 `skipped` 说明这篇早就推过了，不用重复推。

---

## e_paid_blocked

**为什么会出现**

你用了 `--free`，而这条内容必须走云端语音转录（视频没有字幕、没有文案、也不是本地已有字幕的文件）。`--free` 是硬闸：它会在调用任何付费服务之前主动停下，所以不是密钥配错，是当前模式不允许花钱。个别版本也可能表现为缺 `ASR_API_KEY`，本质相同，都按本节处理。

**已保住什么（是否丢数据）**

不丢，而且一分钱没花。标题、作者、时长、简介等元信息已经拿到；音频没有上传，ASR 额度没有被动过；如果之前转过这条音频，缓存命中的转录稿仍会直接复用。

**3 步解决法**

1. 先确认真的需要转录：`clip-distill fetch <url> --preview --json` 看有没有字幕或文案；有的话直接 `--free --save` 就能存。
2. 想用自己已有的 AI：执行 `clip-distill fetch <url> --free --prompt`，把原文和指令复制到网页版 ChatGPT / Claude，全程零密钥。
3. 你明确同意付费转录时，才去掉 `--free`：在 `.env` 填 `ASR_API_KEY`，用 `clip-distill doctor --json` 确认 `ready_modes` 里有 `asr_transcribe`，再跑 `clip-distill fetch <url> --save --json`。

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
