# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 基于 `master`（HEAD `2f70903`）完成 v1.0.0 收口，工作区改动尚未提交（按验收红线未执行 commit/push）：
  - 清理历史过渡脚本 `scripts/{batch,douyin,fetch,siyuan_push}.py` 及旧测试 `tests/test_{batch,douyin,fetch,siyuan_push}.py`。
  - 本机回环绕行：`config.is_local_url` 判断回环地址，提取器、推送与体检对本机地址禁用系统代理，远端仍走代理。
  - `tests/test_core.py` 的 `clean_env` 隔离 `find_dotenv`，避免临时目录位于项目树内时误读根目录 `.env`；新增 `test_is_local_url`。
  - `tests/test_cli_doctor.py` 新增 DTK 缺失/可达/不可达 3 个用例；`.gitignore` 增加 `pytest-of-*/`。
  - 文档同步：`README.md`、`RULES.md`、`SKILL.md`、`docs/TROUBLESHOOTING.md`（安装 TLS 兜底、本机代理、密钥、DTK 排障）。
- 本机实测（2026-12-15）：
  - `uv run ruff check src tests` → `All checks passed!`（0 错误）。
  - `uv run pytest -q` → `87 passed, 1 warning`（urllib3 缺 PySocks 的可选依赖警告）。
  - `uv run clip-distill doctor` → 免费网页/提示词/字幕视频/语音转录/批量提炼可用；`ffmpeg`、`yt-dlp` 正常；`DTK_API_URL=http://127.0.0.1:8000/api/v1/douyin/video` ConnectTimeout；思源 `http://127.0.0.1:6806` 有响应但 HTTP 401（token 无效）。
  - `uv run clip-distill fetch https://example.com --free --save --json` → `ok: true`，生成 `notes\Example Domain.md`（标准 YAML Frontmatter），验收后已删除该测试笔记。

## 当前活跃约束与技术坑
- `uv.lock` 仍未被 Git 跟踪，提交前需决定是否纳入版本库。
- 本会话 DSH 环境注入了重复且带 `[::1]` 的 `NO_PROXY`（用户级为 `localhost,127.0.0.1,::1,192.168.*,10.*,172.16.*`），会让 httpx 初始化抛 `InvalidURL`；验收 fetch 时已在子进程还原为用户级值，正常终端不受影响。若后续要兼容畸形 `NO_PROXY`，需在创建 httpx 客户端前统一清洗。
- 本会话 Python 无法写系统临时目录，pytest `tmp_path` 会回退到项目根目录；`clean_env` 已隔离 `.env`，残留 `pytest-of-1/` 已被 `.gitignore` 忽略。
- 本机思源 401 需在思源「设置 → 关于」重新复制 API token 到根目录 `.env`；DTK 未启动，不影响免费网页/公众号/字幕视频。
- 旧 `scripts/` 迁移脚本与旧测试已删除；当前测试基线 87 项。

## 挂起问题（无则留空）
- 尚未绑定 GitHub `origin` 远程地址；本机思源 token 待用户更新；DTK 服务待启动/核对地址。

## 下一步精确任务
- 用户确认后提交当前收口改动 → 推送 GitHub 并替换 `README.md` 顶部 CI 徽章 `OWNER/REPO` → 干净环境 5 分钟盲测 → 打 `v1.0.0` Tag。
- 台式机衔接：`uv sync --all-groups` → `uv run clip-distill doctor` → `uv run pytest -q`；按需补 `.env`（不入库）。
