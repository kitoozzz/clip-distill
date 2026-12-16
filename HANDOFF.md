# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 基于迁移包工作区完成代码任务块 1/2 与文档 A–D（改动未提交，严格未 commit/push/tag，版本保持 0.1.0，README 占位符未动）：
  - 代码：`config.py` 新增用户级密钥路径 `~/.config/clip-distill/.env`，按「真实环境变量 > 工作区 `.env` > 用户级 `.env`」加载；`extractors/douyin.py` 支持分享口令抠链接、预览优先 DTK、DTK 业务错误透传并脱敏；`doctor.py` 识别 DTK 401 与身份池为空。
  - `SKILL.md`：新增 4 大平台技术与配置总表；优化单条直抓 / 批量或长视频才估费的执行路径；新增 Agent 提炼成本决策；重写密钥与 Cookie 安全规范（彻底删除聊天框代写，改为工作区外 `.env` 或终端临时注入，三条绝对红线）。
  - `docs/TROUBLESHOOTING.md`：重写 `dtk_unreachable`、`e_douyin_403`、`e_cookie_locked`，对齐 DTK v5 的 401 UNAUTHENTICATED（未初始化管理员）、身份池为空不会 10 秒自愈、INVALID_PARAM(drift) 对应 UA 超过 Chrome/154、Chrome v20 App-Bound 不可外部解密、Windows 浏览器来源必锁库；`key_invalid` 同步密钥文件位置。
  - 新增 `docs/dtk-setup.md`：DTK v5 启动、管理员初始化、签发 Key、`/api/v1/douyin/trending` 自检、小号 Cookie/身份池、Chrome/154 UA、browser profile 限制与排障入口。
  - `README.md`：突出 4 大平台表并直链 `docs/dtk-setup.md`；新增接 Agent 后的提炼成本策略；隐私区写入密钥与 Cookie 最佳实践；占位符 `OWNER/REPO`、`<仓库地址>` 原样保留。
  - `PROJECT.md`：同步 96 项测试与本轮打磨成果，动态人话区不含代码文件名或函数名。
- 实测（验收命令，全部 mock，无真联网、未读取本机 `.env`/`cookies.txt`/`cache/`/`notes/`）：
  - `uv run ruff check src tests` → `All checks passed!`（0 错误）。
  - `uv run pytest -q` → `96 passed, 1 warning`（urllib3 缺 PySocks 的可选依赖警告）。

## 当前活跃约束与技术坑
- `uv.lock` 仍未被 Git 跟踪，提交前需决定是否纳入版本库。
- 本会话 DSH 环境注入了畸形 `NO_PROXY`，正常终端不受影响；若后续要兼容，需在创建 httpx 客户端前统一清洗。
- 本会话 Python 无法写系统临时目录，pytest `tmp_path` 会回退到项目根目录；配置类测试夹具已屏蔽工作区 `.env` 与用户级密钥文件。
- 编辑/运行命令需 `danger-full-access` 才能访问本迁移包目录（会话工作区 ACL 异常）。
- 工作区存在未跟踪的 `.env.bak-*` 备份文件，按红线未读取、未删除、未提交，提交前请确认如何处理。

## 挂起问题（无则留空）
- 尚未绑定 GitHub `origin` 远程地址；本机思源 token 待用户更新；DTK 服务待启动/核对地址。

## 下一步精确任务
- 用户确认后提交当前代码与文档改动 → 推送 GitHub 流程另行确认。
- 保持 `--free` 硬闸、禁静默截断、脱敏、`source_key` 缓存、批量断点续跑与熔断不被破坏；实际跑通 DTK v5 后回填真实端口/版本差异到 `docs/dtk-setup.md`。
