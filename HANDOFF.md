# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 发布 `v1.1.0`（交互体验重构、抖音纯 DTK、本地免费 ASR、收藏夹薄封装与首页精简）：
  - 交互与 Skill：`SKILL.md` 扩宽触发词，新增「对用户表达红线」（禁透出 CLI 参数、JSON 字段与命令备忘录），重写 3 步自然语言接入闭环（先亮准备项同意再装 → 本地免费/云端 ASR 二选一科普 → 一次配齐），支持代建空白 `~/.config/clip-distill/.env` 模板。
  - 核心代码：`douyin.py` 彻底移除 `yt-dlp` 回退仅走 DTK；`base.py`/`distill.py`/`doctor.py` 原生支持本机免费 ASR（免 Key、`--free` 放行、`trust_env=False` 绕代理、本机探活）；新增 `douyin-favorites` 子命令封装 DTK v5 收藏夹三接口；`config.py` 与 `doctor.py` 补齐 `dtk_` 与 `Token ` 脱敏、修正 403/404 误判与 Windows Cookie 提示。
  - 文档与首页：精简 `README.md`（一句话定位 + Mermaid 流程图 + 一句话 Agent 上手 + 简表），原详细命令迁移至 `docs/cli-reference.md`；`docs/dtk-setup.md` 与 `docs/TROUBLESHOOTING.md` 补齐 Docker 预检、国内镜像兜底、PowerShell 5.1 原生命令、重启恢复与 `uv` 绝对路径兜底。
  - 版本号：`1.0.0` → `1.1.0`（`pyproject.toml`、`src/clip_distill/__init__.py`、`uv.lock`）。
- 实测证据：
  - `uv run ruff check src tests` → `All checks passed!`（0 错误）。
  - `uv run pytest -q` → `123 passed`（较 v1.0.0 新增 26 项单测）。
  - 破坏性 QA 实测：未配 DTK、死端口本机 DTK/ASR、脏 `--params` 均返回人话报错无堆栈；注入假 `dtk_`/思源 Token 零泄露。

## 当前活跃约束与技术坑
- 五条底线不可破坏：先算账再花钱（`--free` 硬闸，本机免费 ASR 放行）、禁止超长内容静默截断、数据去向明示与密钥脱敏、`source_key` 缓存防重、批量断点续跑与按平台熔断。
- 抖音只走 DTK v5，不再回退 `yt-dlp`；B 站保留 `yt-dlp`。
- 安全红线：严禁读取/打印/提交 `.env`、`.env.*`、`cookies.txt`、`cache/`、`notes/`；PowerShell 5.1 不支持 `&&`、`docker logs` 无 `--no-color`。

## 挂起问题（无则留空）
- 无阻塞项（后续可顺手给 `douyin.py` 的 `httpx.HTTPError` 补一层 `redact_secret`）。

## 下一步精确任务
- 推送 `master` 与 `v1.1.0` 标签到 `origin` 后，确认 GitHub Actions CI 全绿及 GitHub 首页 Mermaid 图渲染正常。
