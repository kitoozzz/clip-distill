# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 发布收尾 `v1.0.0`（仓库 `https://github.com/kitoozzz/clip-distill.git`，作者 `kitoozzz`）：
  - 版本号 `0.1.0` → `1.0.0`（`pyproject.toml`、`src/clip_distill/__init__.py`、`uv.lock`），补齐 `license`、`authors`、`[project.urls]` 与 `LICENSE` 署名。
  - `README.md` 替换 `OWNER/REPO` 与 `<仓库地址>`，补充 `uv tool install git+...`、平台边界、定制说明与升级/卸载指引。
  - `SKILL.md` 补全 6 步自然语言安装闭环（自动拉取、零密钥首篇试跑、四档选配、安全密钥引导、批量 LLM 询问、可定制项与开口示范）及 PowerShell/Bash 命令适配原则。
  - `docs/TROUBLESHOOTING.md` 统一密钥路径指向 `~/.config/clip-distill/.env`；`docs/dtk-setup.md` 补充 PowerShell 语法转换守则。
- 实测证据：
  - `uv run ruff check src tests` → `All checks passed!`（0 错误）。
  - `uv run pytest -q` → `97 passed`（0 失败）。
  - `uv run clip-distill doctor` → 7/7 能力全部 `ok`（含本机思源 200 与 DTK v5 `/api/v1/douyin/trending` 202）。

## 当前活跃约束与技术坑
- 五条底线不可破坏：先算账再花钱（`--free` 硬闸）、禁止超长内容静默截断、数据去向明示与密钥脱敏、`source_key` 缓存防重、批量断点续跑与按平台熔断。
- 安全红线：严禁读取/打印/提交 `.env`、`.env.*`、`cookies.txt`、`cache/`、`notes/`；`.gitignore` 已屏蔽 `.env.*`（保留 `!.env.example`）和 `pytest-of-*/`。
- Windows 本机代理环境可能产生 `urllib3` 缺 `PySocks` 的可选警告（非阻塞，已在 `docs/TROUBLESHOOTING.md#local_proxy` 说明）；本机回环地址已自动 `trust_env=False`。

## 挂起问题（无则留空）
- 无阻塞项。

## 下一步精确任务
- 推送 `master` 分支与 `v1.0.0` 标签到 `origin`，检查 GitHub Actions CI 是否全绿。
- 后续迭代：按社区反馈补齐 macOS/Linux 实测细节；如需发布 PyPI 再补充发布工作流。
