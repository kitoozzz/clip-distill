# Clip-Distill

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
![CI](https://github.com/kitoozzz/clip-distill/actions/workflows/ci.yml/badge.svg)

给 AI Agent 用的极简内容采集与知识提炼工具：把网页、公众号、B站、抖音视频（及收藏夹）和本地音视频，转成干净的 Markdown 笔记，默认存本地（Obsidian 直接可用），按需推入思源笔记。

## 它怎么工作

```mermaid
flowchart LR
    subgraph Input["输入任意内容"]
        I1["网页 / 微信公众号"]
        I2["B站视频 / 本地音视频"]
        I3["抖音视频 / 抖音收藏夹"]
    end

    subgraph Core["Clip-Distill（AI Agent 后台自动执行）"]
        C1["正文与字幕免费直抓"]
        C2["DTK 抖音解析"]
        C3["语音转文字（本地免费 / 云端）"]
        C4["AI 结构化提炼"]
    end

    subgraph Output["干净知识笔记"]
        O1["本地 Markdown / Obsidian"]
        O2["思源笔记（可选防重推送）"]
    end

    I1 --> C1
    I2 --> C1
    I2 --> C3
    I3 --> C2
    C2 --> C3
    C1 --> C4
    C3 --> C4
    C4 --> O1
    O1 --> O2
```

## 能帮你干嘛

- 丢链接直接出笔记：网页、公众号、B站带字幕视频零配置免费直抓。
- 无字幕视频也能转文字：支持本地免费语音模型或云端语音接口，按需二选一。
- 稳定抓抖音与收藏夹：对接自托管 DTK v5，支持单条视频、分享口令与个人收藏夹。
- 全程用大白话操作：接进本地 AI Agent 后，不用记命令、不暴露密钥，说人话就行。

## 怎么用（只要一步）

把本仓库地址和下面这句话一起发给你的本地 AI Agent（Cursor、Claude Code、Codex、Antigravity、WorkBuddy 等）：

> 帮我装好 Clip-Distill（https://github.com/kitoozzz/clip-distill）：先问我要抓什么、再说要装什么，我同意了才动手；语音转文字让我在本地免费和云端之间选；全程说人话，别暴露命令和密钥。

## 支持范围

| 平台 / 内容 | 是否免费 | 说明 |
| --- | --- | --- |
| 公开网页 / 微信公众号 | 免费 | 零配置直抓正文 |
| B 站带字幕视频 | 免费 | 零配置取字幕 |
| 无字幕视频 / 本地音视频 | 可选免费或付费 | 本地免费模型 / 云端语音二选一 |
| 抖音视频与收藏夹 | 解析免费 | 需自托管 DTK v5（见搭建指南） |

> 暂不原生支持小红书、付费专栏、强制登录墙与直播流。

## 进阶文档

- Agent 调度规范：[`SKILL.md`](SKILL.md)
- 命令行与进阶用法：[`docs/cli-reference.md`](docs/cli-reference.md)
- 抖音 DTK v5 搭建指南：[`docs/dtk-setup.md`](docs/dtk-setup.md)
- 常见问题与排障：[`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md)
- 成品笔记样例：[`examples/sample_article.md`](examples/sample_article.md) · [`examples/sample_video_audio_only.md`](examples/sample_video_audio_only.md)
