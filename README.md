# Clip-Distill

把公开网页、公众号文章和带字幕视频，变成干净的 Markdown 笔记。默认存本地，Obsidian 直接可用；思源笔记是可选推送插件。

零配置就能抓公开内容；需要转录、自动提炼或推送时，再按需配置自己的密钥。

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

## 平台能力矩阵

| 平台 | 内容类型 | 免费 / 需密钥 | 所需凭据 | 已知限制 |
| --- | --- | --- | --- | --- |
| 公开网页、博客 | 图文正文 | 免费 | 无 | 需要登录、强反爬、付费墙的页面抓不到 |
| 微信公众号 | 图文文章 | 免费 | 无 | 仅限公开可访问的文章；访问过频会触发验证或提示环境异常 |
| B 站 | 有字幕视频（UP 主字幕 / AI 字幕） | 免费 | 无 | 没有字幕的视频不走免费路径 |
| B 站 | 无字幕视频 | 需密钥（自付 ASR 费用） | `ASR_API_KEY` + `ffmpeg` | 音频分片会上传到你的 ASR 服务商，时长越长费用越高 |
| 抖音 | 公开短视频 | 免费可拿元信息与平台自带文案；完整转录需密钥 | 部分链接需 cookie；建议配 `DTK_API_URL` | 风控会返回 403，图文作品没有音轨 |
| 任意平台 | 本地音视频文件 | 需密钥（自付 ASR 费用） | `ASR_API_KEY` + `ffmpeg` | 不上传整段视频，只上传抽出的低码率音频分片 |
| 任意平台 | 自动提炼成结构化笔记 | 需密钥（自付 LLM 费用） | `LLM_API_KEY` | 不想配就用 `--prompt` 交给网页版 AI |
| 思源笔记 | 推送入库（可选插件） | 免费 | `SIYUAN_API_URL` / `SIYUAN_TOKEN` / `SIYUAN_NOTEBOOK_ID` | 需要思源正在运行 |

关于 cookie：B 站公开视频通常不需要；会员内容、收藏夹、抖音登录态需要。推荐导出 Netscape 格式的 `cookies.txt`，在 `.env` 里写 `YTDLP_COOKIES_FILE=./cookies.txt`，比让程序直接读浏览器数据库稳。Windows 上 Chrome 开着时读不到 cookie 属于已知问题，处理见 [`e_cookie_locked`](docs/TROUBLESHOOTING.md#e_cookie_locked)。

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
| 提示找不到 ffmpeg | 没装或没进 PATH | [`e_ffmpeg_missing`](docs/TROUBLESHOOTING.md#e_ffmpeg_missing) |
| 视频抓不了，说没密钥 | 视频无字幕，需要云端转录 | [`e_asr_key_missing`](docs/TROUBLESHOOTING.md#e_asr_key_missing) |
| Windows 上读不到 Chrome cookie | Chrome 运行时锁住 cookie 数据库 | [`e_cookie_locked`](docs/TROUBLESHOOTING.md#e_cookie_locked) |
| 抖音下载返回 403 | 防盗链或风控 | [`e_douyin_403`](docs/TROUBLESHOOTING.md#e_douyin_403) |
| 公众号提示环境异常 | 访问频繁、文章删除或违规 | [`e_wechat_blocked`](docs/TROUBLESHOOTING.md#e_wechat_blocked) |
| 笔记只有一部分内容 | 懒加载、字幕截断、分段失败 | [`e_partial_content`](docs/TROUBLESHOOTING.md#e_partial_content) |
| 推送思源失败 | 思源没启动或配置不对 | [`e_siyuan_offline`](docs/TROUBLESHOOTING.md#e_siyuan_offline) |

完整 12 个错误码、每个都带「为什么 / 丢了什么 / 3 步解决」，见 [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md)。

## 文档

- [`SKILL.md`](SKILL.md)：Agent 调度规范、三条铁律、落库约定
- [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md)：结构化排障手册
- `templates/`：教程、观点拆解、深度长文三套提炼模板
