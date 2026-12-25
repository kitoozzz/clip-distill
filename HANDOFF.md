# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 已完成 `v1.1.1` 验收、升版与发版（基于 `9bcd565` + `fb23d5c`）：
  - `SKILL.md` / `RULES.md`：`SKILL.md` 首屏新增 <=20 行「抖音与思源高频排障速查表」（标注仅限 Agent 内部执行，覆盖 5 类高频报错与 PowerShell 一行命令）；`RULES.md` 补录 `douyin_favorites.py` 与 `douyin-favorites` 子命令。
  - `doctor.py`：`_dtk_scope_summary()` 兼容 DTK v5 `/api/v1/auth/me` 实际返回的 `payload["data"]["user"]["scopes"]`，保留 `payload["scopes"]` 与 `payload["data"]["scopes"]` 回退。
  - `extractors/base.py` / `extractors/douyin.py`：统一 `UA` 常量升级为 `Chrome/154.0.0.0`，`DL_HEADERS` 复用 `base.py` 的 `UA`。
  - `models.py` / `extractors/{base,douyin,bilibili,local}.py` / `sinks/markdown.py` / `cli.py`：`ExtractResult` 新增可选 `warnings: list[str]` 与共享 `LOW_INFO_WARNING`；新增 `low_info_warnings()` 判定纯 BGM/低信息量，在提取、缓存命中、Markdown 落盘/校验与 CLI 人类/`--json` 输出中透出。
  - 升版发版：`pyproject.toml`、`src/clip_distill/__init__.py`、`uv.lock` 版本号升至 `1.1.1`，合入 `master`、打标 `v1.1.1` 并推送 `origin`，清理临时 worktree `feat-4opts`。
- 实测证据：
  - `uv run ruff check src tests` → `All checks passed!`（0 错误）。
  - `uv run pytest -q` → `140 passed`（全绿）。

## 当前活跃约束与技术坑
- 五条底线不可破坏：先算账再花钱（`--free` 硬闸，本机免费 ASR 放行）、禁止超长内容静默截断、数据去向明示与密钥脱敏、`source_key` 缓存防重、批量断点续跑与按平台熔断。
- 抖音只走 DTK v5，不再回退 `yt-dlp`；B 站保留 `yt-dlp`。
- 安全红线：严禁读取/打印/提交 `.env`、`.env.*`、`cookies.txt`、`cache/`、`notes/`；PowerShell 5.1 不支持 `&&`、`docker logs` 无 `--no-color`。

## 挂起问题（无则留空）
- 无阻塞项。

## 下一步精确任务
- `v1.1.1` 已验收并发布至 `master` 与远端 `origin`，可推进本地目录改名或后续迭代。
