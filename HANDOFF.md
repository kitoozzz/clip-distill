# AI 技术交接现场（每次覆盖重写，<= 40 行）

## 最近一次变更与实测证据
- 完成开源 1.0 路线 M1 阶段（4 路并发开发 + 审查联调）：
  - `src/clip_distill/` 标准化打包（`clip-distill` CLI：`doctor / fetch / push`，全命令 `--json`）；
  - `extractors/` 拆分为 `base/web/bilibili/douyin/local`（消除循环导入、B 站多 P `source_key` 防撞、音频 SHA-256 缓存、`cookies.txt` 优先）；
  - 12 个标准错误码（`errors.py`）+ `docs/TROUBLESHOOTING.md` + `SKILL.md` + `README.md` + `.github/workflows/ci.yml`。
- 实测：`uv run ruff check src tests` 0 错误；`uv run pytest -q` 64 passed；无 API Key 下 `clip-distill doctor --json` 返回 `ok: true`；`clip-distill fetch https://httpbin.org/html --free --save --json` 3 秒落盘成功。

## 当前活跃约束与技术坑
- `scripts/` 暂保留作过渡兼容，待 M3 批量模块完全迁移进 `src/clip_distill/batch.py` 后统一清理。
- 1.0 五条底线：先说明费用再执行、诚实标注内容覆盖度、日志脱敏且说明数据去向、已做完的不重做、失败不毁已有成果。
- 代码规范：PEP 8 + 类型标注，日志与终端禁止 emoji，不再为凑总行数压缩单行代码。

## 挂起问题（无则留空）
- 网页命中纯文本缓存时 `title` 为空（将在 M2-A 补元信息缓存修复）；`paid_service_used` 尚未在真实调用 ASR 后回填（将在 M2-A 补齐）。

## 下一步精确任务
- 目标：执行 M2（3 路并发：M2-A 元信息缓存与付费服务回填 / M2-B `distill.py` 禁静默截断与费用预览 / M2-C 思源幂等加固、笔记校验与 CLI `estimate` & `distill`）。
- 完成标准：新增单测与全量 `pytest` / `ruff` 100% 绿灯，超长原文绝不静默截断，未授权绝不调付费服务。
