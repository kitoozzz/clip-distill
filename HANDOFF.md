# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 修复抖音收藏夹（DTK v5）链路 6 项问题并同步文档：
  - `config.py` / `.env.example`：新增可选字段 `dtk_identity_id: str = ""` 读取 `DTK_IDENTITY_ID`；`.env.example` 补注释。
  - `douyin_favorites.py`：`FAVORITES_PATHS["collection"]` 改为 `/api/v1/douyin/collection/posts`；新增 `DEFAULT_WAIT = 30` 与动态超时 `max(TIMEOUT, wait_seconds + 15)`（不可转数字回退 `TIMEOUT + 15`）；拦截 HTTP `202` 抛 `ClipError(E_NO_MEDIA)` 带 `task_id`；`identity` 为空回退 `settings.dtk_identity_id`；401/403 带 `identity` 或 `FORBIDDEN_SCOPE` 时明确提示需 `douyin:read` + `identity:manage`。
  - `cli.py`：`_favorites_items()` 改为递归解包嵌套字典信封；更新 `--identity` help 文案注明 `DTK_IDENTITY_ID` 回退。
  - `doctor.py`：`_check_dtk()` 在 `token` 非空且 trending 探活 `ok` 时 best-effort 调 `GET /api/v1/auth/me`（2.0s、绕本机代理、异常/非 200 静默跳过），按 `scopes` 补权限摘要，老用户仅 `douyin:read` 仍保持 `STATUS_OK` 与 `ready_modes` 含 `douyin_engine`。
  - `extractors/douyin.py`：`_call_dtk()` 遇 HTTP `202` 抛清晰 `ClipError(E_NO_MEDIA)`；`httpx.HTTPError` 报错套 `redact_secret(str(err))`。
  - 文档同步：`docs/dtk-setup.md`、`SKILL.md`、`docs/cli-reference.md`、`docs/TROUBLESHOOTING.md`（两档 scopes、`DTK_IDENTITY_ID` 与 `/api/v1/admin/identities` 查询、`collection/posts`、404 直链本地转录兜底）。
- 实测证据：
  - `uv run ruff check src tests` → `All checks passed!`（0 错误）。
  - `uv run pytest -q` → `132 passed`（较 v1.1.0 新增 9 项单测）。

## 当前活跃约束与技术坑
- 五条底线不可破坏：先算账再花钱（`--free` 硬闸，本机免费 ASR 放行）、禁止超长内容静默截断、数据去向明示与密钥脱敏、`source_key` 缓存防重、批量断点续跑与按平台熔断。
- 抖音只走 DTK v5，不再回退 `yt-dlp`；B 站保留 `yt-dlp`。
- 安全红线：严禁读取/打印/提交 `.env`、`.env.*`、`cookies.txt`、`cache/`、`notes/`；PowerShell 5.1 不支持 `&&`、`docker logs` 无 `--no-color`。

## 挂起问题（无则留空）
- 无阻塞项（`douyin.py` 的 `httpx.HTTPError` 脱敏已完成）。

## 下一步精确任务
- 提交本次抖音收藏夹修复改动，合并/推送至远端并确认 GitHub Actions CI 全绿。
