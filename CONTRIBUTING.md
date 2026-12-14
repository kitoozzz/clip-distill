# 贡献指南

改动小、说明清楚、测试过，就足够了。不需要先写长篇方案。

## 环境

需要 Python 3.11+ 和 [uv](https://docs.astral.sh/uv/)。

```bash
git clone https://github.com/<你的账号>/clip-distill.git
cd clip-distill
uv sync --all-groups
```

`--all-groups` 会一并装齐测试和代码检查的依赖。

## 提交前跑这三条

```bash
uv run ruff check src tests
uv run pytest
uv run clip-distill doctor
```

前两条必须全绿，`pytest` 里有不依赖外网和密钥的用例，失败就是失败，不要跳过。第三条用来确认基础免费采集还能用。

## 提 PR 前的三条自检

1. **改动范围对得上**：只动你要解决的问题，不顺手重构无关代码，不新增没人用到的配置项。
2. **失败路径想过了**：出错时本地文件不能被破坏，重跑要能接着上次继续，不要新增静默截断或静默丢弃。
3. **文档和代码一致**：命令参数、JSON 字段、错误码如果有变化，`README.md`、`SKILL.md`、`docs/TROUBLESHOOTING.md` 同步改。

PR 描述里写清三件事：改了什么、为什么这么改、怎么验证的（贴命令和结果）。

## Issue 反馈模板

提 Issue 时建议带上这些内容，能省掉好几轮来回：

```text
## 现象
一句话说明发生了什么。

## 复现步骤
1. 执行的完整命令
2. 期望结果
3. 实际结果

## 环境
- 操作系统：
- Python 版本（`python -V`）：
- clip-distill 安装方式与 commit hash：
- 相关配置项是否已填（只写有无，不要贴密钥）：

## 报错信息
粘贴 `clip-distill ... --json` 的输出（会自动脱敏，但仍请自己看一眼有没有敏感信息）。

## 已排除
已经试过哪些方向、结果如何。
```

## 几条约定

- 不新增自研 Web 前端、本地数据库、常驻后台进程这类重组件。
- 新增平台或接口，先看 `docs/TROUBLESHOOTING.md` 的错误码表，不要造重复的错误码。
- 涉及付费能力的改动，默认必须先经过用户显式同意才允许花钱。
- 提交信息用中文或英文都行，写清做了什么即可。
