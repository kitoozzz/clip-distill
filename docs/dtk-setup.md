# DTK 实战手册（抖音抓取）

这份手册面向 **Agent 和用户**，所有命令都可以按步骤照抄。目标是：把 `Douyin_TikTok_Download_API`（下称 DTK）在本机跑起来，拿到可用 API Key，导入一份抖音 Cookie，最后用 `clip-distill` 的一条命令确认彻底跑通。

先记住三件事：

1. **网页、公众号、B 站带字幕视频完全不需要 Docker，也不需要 DTK**，`clip-distill fetch <url> --free --save` 直接抓。
2. **只有抓抖音才必配 DTK**。主推实测稳定的 **DTK v5**；`clip-distill` 同时向下兼容 v4。
3. 本文所有 `dtk_xxxxxxxxxxxx_...`、`<管理员密码>`、`<Cookie 内容>` 都是占位符。**任何真实密钥、密码、Cookie 都不要发进 AI 聊天框、不要提交 Git、不要写进文档或截图。**

---

## 适用前提：先判断要不要装

| 目标 | 是否需要 Docker / DTK | 说明 |
| --- | --- | --- |
| 公开网页、博客 | 不需要 | `clip-distill fetch <url> --free --save` |
| 微信公众号文章 | 不需要 | 仅限公开可访问的文章 |
| B 站带字幕视频 | 不需要 | 免费路径直接抓字幕 |
| 抖音（任意频率） | **必须配 DTK** | DTK v5 是唯一稳定方案；没配 DTK 时不要默认拿大概率 403 的 `yt-dlp` 反复试 |

`clip-distill` 的对接方式（与代码一致）：

- 配置了 `DTK_API_KEY`：请求 `GET <DTK_API_URL>/api/v1/douyin/video?...`（DTK v5）。
- 未配置 `DTK_API_KEY`：回退到 `GET <DTK_API_URL>/api/hybrid/video_data?...`（兼容 DTK v4）。

所以用 **v5** 时，`DTK_API_URL` 和 `DTK_API_KEY` 两个都要填；用 **v4** 时只填 `DTK_API_URL`（v4 镜像常见端口为 `8080`，v5 默认是 `8000`，以你实际启动的端口为准）。

最终写入 `clip-distill` 的配置（放在项目根 `.env` 或 `~/.config/clip-distill/.env`，二选一，切勿提交 Git）：

```dotenv
DTK_API_URL=http://127.0.0.1:8000
DTK_API_KEY=dtk_xxxxxxxxxxxx_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

---

## 步骤 1：启动 DTK

### 1.1 Windows 先做磁盘调整（强烈建议）

DTK 的核心镜像约 4.5 GB，加上浏览器镜像约 6.3 GB，再算数据卷和构建缓存，很容易把 C 盘吃满。安装 Docker Desktop 前先做两件事：

1. **Docker Desktop 安装位置改到 D 盘**：安装向导里把安装目录改到 D 盘（例如 `D:\Docker\DockerDesktop`）。
2. **镜像与数据目录改到 D 盘**：打开 Docker Desktop → **Settings → Resources → Advanced → Disk image location**，改到 D 盘目录（例如 `D:\Docker\data`）→ Apply & restart。

确认 Docker 可用（Compose 需要 v2.24 或更高）：

```bash
docker --version
docker compose version
```

### 1.2 Docker 启动（首选，v5）

以下命令都在 DTK 仓库根目录执行，**不要省略 `-p dtk` 和 `-f docker/compose.yml`**（仓库根目录下没有 `compose.yml`）。

```bash
git clone https://github.com/Evil0ctal/Douyin_TikTok_Download_API.git
cd Douyin_TikTok_Download_API
```

在仓库根目录创建 `.env`（不是 `docker/` 目录下）。下面用 `openssl` 生成三个随机密钥：

```bash
POSTGRES_PASSWORD=$(openssl rand -hex 24)
REDIS_PASSWORD=$(openssl rand -hex 24)
cat > .env <<EOF
DTK_SECRET_KEY=$(openssl rand -base64 48)
POSTGRES_PASSWORD=${POSTGRES_PASSWORD}
REDIS_PASSWORD=${REDIS_PASSWORD}
DTK_DATABASE_URL=postgresql+asyncpg://dtk:${POSTGRES_PASSWORD}@postgres:5432/dtk
DTK_REDIS_URL=redis://:${REDIS_PASSWORD}@redis:6379/0
EOF
```

> Windows 没有 `openssl` 时，在 Git Bash 里执行上面这段；或在 PowerShell 里用 .NET 随机数生成同样的变量。`DTK_SECRET_KEY` 至少 32 个字符；事后更换它会导致已存 Cookie 与代理凭据无法解密，生成一次并妥善备份。
>
> `.env` 已在 DTK 仓库的 `.gitignore` 里，绝不要提交或发给别人。

启动核心服务（postgres、redis、migrate、api、worker）：

```bash
docker compose -p dtk -f docker/compose.yml up -d --wait --wait-timeout 300
```

第一次会本地构建 `dtk-app` 镜像，等几分钟；`--wait` 成功返回说明 API 的 `/readyz` 已就绪。默认 API 发布在 `127.0.0.1:8000`，用浏览器打开 `http://127.0.0.1:8000/readyz` 或 `http://127.0.0.1:8000/swagger` 确认。

#### 默认没有开启 browser profile（重要）

默认 compose **只启动核心服务，不启动 `browser-rpc`**，也没有配置 `DTK_BROWSER_RPC_URL`。这种状态下：

- 身份池**一开始就是空的，而且会一直空着**；
- 任何抖音内容请求都会失败并返回 `503 IDENTITY_POOL_EXHAUSTED`；
- 必须走下面两条路之一：**手动导入 Cookie**（见步骤 4），或者**开启 browser profile** 让无头浏览器自动铸造游客身份。

开启 browser profile 需要同时做两件事（容器跑起来 + 告诉 api/worker 地址）：

```bash
# 1) 在仓库根目录 .env 追加 browser-rpc 地址
echo 'DTK_BROWSER_RPC_URL=http://browser-rpc:9000' >> .env

# 2) 构建浏览器镜像 dtk-browser-rpc:dev（只在开了 --profile browser 时）
docker compose -p dtk -f docker/compose.yml --profile browser build browser-rpc

# 3) 带 profile 启动
docker compose -p dtk -f docker/compose.yml --profile browser up -d --build
docker compose -p dtk -f docker/compose.yml --profile browser ps
```

- 浏览器容器是最重的组件（预热后约 2.57 GiB、最多 4 核 CPU），**建议机器有 8 GB 以上内存**。
- 自动铸造是慢节奏的：worker 每 60 秒最多补 1 个身份，从低水位补到目标数量（默认 8）需要几分钟，别刚开容器就压测。
- 不开浏览器容器、只手动导入 Cookie 是**受支持的正常运行方式**，不是故障。对偶尔使用或内存紧张的本机，推荐手动导入。

### 1.3 源码启动（备选，不用 Docker）

v5 源码运行需要：**Python 3.12+、uv、PostgreSQL 17（必须带 TimescaleDB 扩展）、Redis 8**；想构建控制台还需要 Node 22。命令都在 DTK 仓库根目录执行：

```bash
# 1) 准备 PostgreSQL 与 Redis（自己已有就跳过；下面用仓库自带测试夹具举例）
docker compose -p dtk-test -f docker/compose.test.yml up -d --wait
# 测试夹具：postgres 在 127.0.0.1:55432（库 dtk_test），redis 在 127.0.0.1:56379
# 注意：测试夹具数据在 tmpfs，down -v 会清空，只适合本机调试

# 2) 安装依赖并写 .env
uv sync --all-extras
cat > .env <<'EOF'
DTK_SECRET_KEY=replace-with-openssl-rand-base64-48
DTK_DATABASE_URL=postgresql+asyncpg://dtk:dtk_test_password@127.0.0.1:55432/dtk_test
DTK_REDIS_URL=redis://127.0.0.1:56379/0
DTK_BIND_HOST=127.0.0.1
DTK_BIND_PORT=8000
EOF

# 3) 建表
uv run alembic upgrade head        # 或：uv run dtk migrate

# 4) 两个终端分别启动 API 和 worker
uv run dtk serve --reload          # API 监听 127.0.0.1:8000
uv run dtk worker                   # 任务 worker
```

- 控制台可选构建：`cd web && npm ci && npm run build`（产物在 `web/dist`，API 会自动提供）。
- 源码方式下 `browser-rpc` 没有 CloakBrowser 时只有 `fake` 后端，产不出平台认可的身份；源码跑就用手动导入 Cookie（步骤 4）。
- 源码方式的 `dtk` 命令需加 `uv run` 前缀，例如 `uv run dtk user create ...`；Docker 方式则通过 `exec api dtk ...` 执行。

### 1.4 写入 clip-distill 的 DTK 地址

在 `clip-distill` 项目根 `.env` 或 `~/.config/clip-distill/.env` 写：

```dotenv
DTK_API_URL=http://127.0.0.1:8000
DTK_API_KEY=
```

`DTK_API_KEY` 在步骤 3 签发后再补。

> 本机开了代理（梯子）时，`HTTP_PROXY` / `HTTPS_PROXY` 可能把发往 `127.0.0.1` 的请求也带走，表现为连不上 DTK。先关代理再试；`clip-distill` 对本机回环地址已跳过系统代理。详见 `docs/TROUBLESHOOTING.md#local_proxy`。

---

## 步骤 2：初始化管理员账号（避免盲撞 401）

**没有管理员账号时，拿旧 Key 或错误路径调接口只会得到 `401 UNAUTHENTICATED`，不会提示“实例还没初始化”**，很容易误以为是 Key 填错或服务没起。所以先确认并创建管理员。

查看现有账号：

```bash
docker compose -p dtk -f docker/compose.yml exec api dtk user list
```

没有管理员就创建。密码要求 **8~256 位**，**只在你自己的终端里输入，严禁发进 AI 聊天框，也不要写进脚本或命令行历史**。

```bash
# 方式 A（推荐）：交互输入两次，密码不回显
docker compose -p dtk -f docker/compose.yml exec api dtk user create admin --role admin

# 方式 B：脚本/管道写法，-T 关闭 TTY，--stdin 从标准输入读一行密码
# 把下面占位符替换成你自己输入的密码再执行
printf '%s\n' '<管理员密码占位符>' | \
  docker compose -p dtk -f docker/compose.yml exec -T api \
  dtk user create admin --role admin --stdin
```

- 管理员用户名本文统一用 `admin`，可以换成你自己的名字（3~64 位，字母数字开头）。
- 源码运行把 `docker compose ... exec api dtk ...` 换成 `uv run dtk ...`。
- 创建后可再跑一次 `dtk user list`，确认 `admin` 角色为 `admin`。
- 忘记密码可在容器内重置：`docker compose -p dtk -f docker/compose.yml exec api dtk user passwd admin`。

---

## 步骤 3：签发 API Key

DTK 的 CLI **没有直接签发 API Key 的命令**。正确流程是：用管理员账号登录拿 `dtk_session` cookie → 用该会话调 `POST /api/v1/admin/api-keys`。

以下命令以 Git Bash / WSL / Linux 的 `curl` 为准；Windows PowerShell 里请用 `curl.exe`，路径 `$HOME` 换成 `$env:USERPROFILE`。所有 `<...>` 都是占位符。

```bash
export DTK_API=http://127.0.0.1:8000
export COOKIE_JAR="$HOME/.config/clip-distill/dtk-session.cookies"
mkdir -p "$HOME/.config/clip-distill"
chmod 700 "$HOME/.config/clip-distill"
```

### 3.1 登录拿 dtk_session

```bash
curl -sS -X POST "$DTK_API/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -c "$COOKIE_JAR" \
  -d '{"username":"admin","password":"<管理员密码占位符>"}'
```

- 在你自己终端里把 `<管理员密码占位符>` 替换成真实密码再执行，不要发到聊天框。
- 成功后 `dtk_session` cookie 写入 `$COOKIE_JAR`；会话有效期 7 天，不做控制台操作不会自动续期。
- `COOKIE_JAR` 放在 `~/.config/clip-distill/` 或临时目录，**不要放仓库目录、不要提交 Git**；签完 Key、导完 Cookie 后删掉。

### 3.2 签发 Key

```bash
curl -sS -X POST "$DTK_API/api/v1/admin/api-keys" \
  -H 'Content-Type: application/json' \
  -b "$COOKIE_JAR" \
  -d '{"name":"clip-distill","scopes":["douyin:read","tiktok:read"]}'
```

- `name`：1~128 位，按用途/主机命名，例如 `clip-distill`。
- `scopes`：抓抖音**必须**带 `douyin:read`；需要 TikTok 再带 `tiktok:read`，不需要可以去掉。只给读权限，不要给 `admin` 或 `identity:manage`。
- 可选字段：`rate_limit`（每分钟请求数）、`expires_at`（未来 ISO 时间；过期即失效）。
- 响应形如：

```json
{
  "success": true,
  "data": {
    "id": "<key-id>",
    "name": "clip-distill",
    "prefix": "dtk_xxxxxxxxxxxx",
    "scopes": ["douyin:read", "tiktok:read"],
    "key": "dtk_xxxxxxxxxxxx_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
    "warning": "this is the only time the full key is shown; store it now"
  }
}
```

**完整 Key 只在创建响应里出现这一次**，之后任何接口都查不回来；丢了只能重新签发再换。拿到后立刻写入安全位置，二选一：

```bash
# 方式 A：写入用户级密钥文件（推荐，多个项目共用，项目根 .env 可留空）
cat >> "$HOME/.config/clip-distill/.env" <<'EOF'
DTK_API_URL=http://127.0.0.1:8000
DTK_API_KEY=dtk_xxxxxxxxxxxx_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
EOF
chmod 600 "$HOME/.config/clip-distill/.env"

# 方式 B：只在当前终端临时使用（关闭终端即失效）
export DTK_API_KEY='dtk_xxxxxxxxxxxx_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx'
```

把示例中的 `dtk_xxxxxxxxxxxx_...` 换成你刚拿到的完整 Key。**不要**把 Key 发进聊天框、贴到截图、写进代码或提交 Git。

验证 Key 是否可用（不消耗身份，最轻量）：

```bash
curl -sS -H "Authorization: Bearer $DTK_API_KEY" "$DTK_API/api/v1/auth/me"
```

返回 `success: true` 且包含 `scopes` 即 Key 有效。也可用 `X-API-Key: <key>` 请求头，二选一。撤销 Key：`DELETE /api/v1/admin/api-keys/{key_id}`。

---

## 步骤 4：安全获取并导入抖音 Cookie

### 4.1 先把风险说清楚

- 带登录态的 Cookie（含 `sessionid` / `sid_guard` 等）**等同于交出这个抖音账号的登录凭证**。导入后 DTK 会在预检结果里给出 `logged_in_session` 警告，这是正常的风险提示，不是报错。
- **强烈建议使用专门注册的抖音小号**，绝不要用主账号。账号有被风控或封禁的可能，后果自负。
- 关注预检返回的 `expires_at`（从 `sid_guard` 解析出的登录过期时间）。到期前提前换一份 Cookie 重新导入；DTK 在到期前 3 天也会发出 `cookie_expiring` 提醒。
- 绝不把 Cookie 发进 AI 聊天框、上传网盘、提交 Git 或截图。放在本机临时文件里，导入成功后删掉临时文件。

### 4.2 怎么导出（Chrome v20 的坑）

Chrome v20 使用 **App-Bound Encryption** 加密 Cookie，外部脚本/解密工具解不开。**唯一稳妥的两种方式**都是在浏览器内完成：

1. **推荐：浏览器扩展 `Get cookies.txt LOCALLY`**
   - 用抖音小号登录 `https://www.douyin.com/`；
   - 在扩展里选择只导出 `douyin.com` 的 Cookie，保存为本机临时文件（例如 `cookies.txt`，Netscape 格式）。
2. **备选：DevTools 手动导出**
   - 打开 `https://www.douyin.com/`，按 F12 → **Network** → 刷新页面 → 点开任意一个发往 `www.douyin.com` 的请求；
   - 在 **Request Headers** 里复制完整的 `Cookie:` 请求头值（`Cookie:` 前缀可保留，导入会自动识别）；
   - 或在 DevTools → Application → Cookies 里手工复制名称和值。

**红线警告：严禁复制或指向 Chrome 的 Profile 目录**（例如 `%LOCALAPPDATA%\Google\Chrome\User Data`），也不要让任何工具、脚本或 `--user-data-dir` 去读它。插件读取正在使用的 Profile 数据库可能导致 **Chrome 清空登录态、账号被登出**。只通过扩展导出或 DevTools 复制，不要碰 Profile 目录本身。

### 4.3 最大深坑：UA 指纹 drift

导入时 DTK 会从 `user_agent` 解析出 `browser_family` 和 `browser_major`，再匹配内置的 TLS/协议指纹：

- DTK 内置指纹**最高只到 `Chrome154`**（`profile: "Chrome154"`）。
- 严格容差为 **`drift <= 2` 个大版本**：`Chrome154/155/156` 直接通过；`157/158` 只告警（drift 3~4，仍能用）；**`drift >= 5`（如 Chrome 159 对应 drift 5）直接失败**。
- 现象：填了 Chrome 159 的 UA，`dry_run: true` 预检能过（`usable: true`），但一调接口就炸：

```json
{
  "success": false,
  "error": {
    "code": "INVALID_PARAM",
    "message": "...",
    "details": {
      "browser_family": "chrome",
      "browser_major": 159,
      "profile": "Chrome154",
      "drift": 5
    }
  }
}
```

**标准做法**：导入时 `user_agent` 直接按 Chrome 154 填完整 UA，同时固定语言和时区：

```json
"user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36",
"language": "zh-CN",
"timezone": "Asia/Shanghai"
```

预检里的 `browser_major` 必须是 `154`，不要用你本机 Chrome 的真实版本号。

### 4.4 先 dry_run 预检，再正式导入

`POST /api/v1/admin/identities/import` 会自动识别 Netscape `cookies.txt`、`Cookie:` 请求头、DevTools JSON。它需要 **operator 及以上角色**：用步骤 3 保存的管理员会话 `-b "$COOKIE_JAR"` 即可；只有 `douyin:read` 的 Key 调这个接口会返回 `403 FORBIDDEN_SCOPE`。

为了避免把 Cookie 写进命令行历史，先用本地 Python 把请求体生成到临时文件（以下在 `clip-distill` 项目目录、Git Bash 中执行；`cookies.txt` 是你刚导出的本机临时文件）：

```bash
python - <<'PY'
import json
from pathlib import Path

cookies = Path("cookies.txt").read_text(encoding="utf-8")
payload = {
    "platform": "douyin",
    "cookies": cookies,
    "user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"
    ),
    "language": "zh-CN",
    "timezone": "Asia/Shanghai",
    "dry_run": True,
}
Path("dtk-import-preview.json").write_text(
    json.dumps(payload, ensure_ascii=False), encoding="utf-8"
)
PY

curl -sS -X POST "$DTK_API/api/v1/admin/identities/import" \
  -H 'Content-Type: application/json' \
  -b "$COOKIE_JAR" \
  --data-binary @dtk-import-preview.json
```

预检响应里重点检查 `data.report` 这些字段：

| 字段 | 期望 / 含义 |
| --- | --- |
| `detected_format` | `netscape` / `header` / `json_array` / `loose`，应与你导出的格式一致 |
| `detected_platform` | 应为 `douyin` |
| `authenticated` | 带登录态应为 `true`；`false` 说明没带上 `sessionid` 等会话 Cookie |
| `usable` | 必须为 `true`，否则不能存 |
| `expires_at` | 从 `sid_guard` 解析的登录过期时间（ISO 时间）；记下来，到期前提前换 Cookie |
| `missing_required` | 必须为空；缺少必需 Cookie（如 `ttwid`）会列在这里 |
| `warnings` / `warning_codes` | 登录态 Cookie 会出现 `logged_in_session` 警告，属预期 |
| `browser_family` / `browser_major` | 应为 `chrome` / `154`，不是 154 就回去改 UA |

确认 `usable: true`、`missing_required: []`、`browser_major: 154` 后，把 `dry_run` 改成 `false` 正式导入：

```bash
python -c "import json,pathlib; p=pathlib.Path('dtk-import-preview.json'); d=json.loads(p.read_text(encoding='utf-8')); d['dry_run']=False; p.write_text(json.dumps(d,ensure_ascii=False),encoding='utf-8')"

curl -sS -X POST "$DTK_API/api/v1/admin/identities/import" \
  -H 'Content-Type: application/json' \
  -b "$COOKIE_JAR" \
  --data-binary @dtk-import-preview.json
```

成功返回 `data.stored: true` 与 `data.identity_id`。之后清理临时文件与会话 Cookie（Cookie 内容已加密存入 DTK 数据库）：

```bash
rm -f cookies.txt dtk-import-preview.json "$COOKIE_JAR"
```

- 控制台「身份池」页面（`http://127.0.0.1:8000/`）也能看到刚导入的身份，之后可在抽屉里检查登录态、备注和轮换范围。
- 如果希望这个登录身份只服务需要登录的接口（如作者作品翻页），可在控制台把它的轮换设为「只用于下面勾选的接口」，避免把登录账号浪费在游客也能答的请求上。

---

## 步骤 5：一键自检（Smoke Test）

### 不要这样测（会误判）

- **不要拿假的 video id 调 `/api/v1/douyin/video`**：不存在的内容会返回 `404 NOT_FOUND`，这不是 DTK 故障，也别拿它判断服务是否可用。
- **不要调 `search/posts` 测抖音**：抖音不提供搜索，接口会返回 `UNSUPPORTED_CONTENT`（`details.supported` 会列出支持的平台）。

### 正确测法

**方式一（推荐，不依赖具体视频）：调抖音热榜**

```bash
curl -sS -H "Authorization: Bearer $DTK_API_KEY" \
  "$DTK_API/api/v1/douyin/trending?board=hot&wait=15"
```

看到 `"success": true` 即说明 DTK 服务、API Key、身份池和抖音上游链路全通。`board` 可选 `hot`（默认）、`entertainment`、`society`、`challenge`。如果返回 `202` 与任务 id，等几秒再按任务查询，或加大 `wait`。

**方式二：`clip-distill` 体检**

在 `clip-distill` 项目目录执行：

```bash
uv run clip-distill doctor --json
```

检查 JSON 报告里：

- `checks` 中 `name` 为 `dtk_api_url` 的条目 `status` 是 `ok`；
- `ready_modes` 包含 `douyin_engine`。

看到这两点即彻底跑通。如果 `dtk_api_url` 是 `warn`，看它的 `detail` 与 `fix_hint`：`401 UNAUTHENTICATED` 回步骤 2/3；`IDENTITY_POOL_EXHAUSTED` 回步骤 4 或开 browser profile；`连接失败` 查 Docker 是否启动、端口和本机代理。

### 真实抓一条抖音

```bash
uv run clip-distill fetch "<抖音分享口令或链接>" --save --json
```

- **分享口令现在支持自动抠链接**：从抖音「分享 → 复制链接」得到的整段口令可以直接粘进命令（用引号包住），程序会自动提取其中的 `https://...` 链接，不需要手工裁。
- 如果底层接口报错或短链解析失败，改让用户发**网页链接**（`https://www.douyin.com/video/<作品id>`），或在抖音里用「分享 → 复制链接」重新拿一条干净的 `https://v.douyin.com/.../` 链接再试。
- 抖音图文作品没有音轨；需要完整转录时仍要配置 ASR（见主 README）。

---

## 常见报错速查

| 现象 / 错误 | 原因 | 处理 |
| --- | --- | --- |
| `401 UNAUTHENTICATED`，且没有任何“未初始化”提示 | 没有管理员账号，或 Key 无效 / 过期 / 撤销 | 先按步骤 2 建管理员，再按步骤 3 签发 / 更新 Key |
| `503 IDENTITY_POOL_EXHAUSTED`（“当前无可用身份”） | 身份池为空；默认 compose 没开 browser profile | 按步骤 4 导入 Cookie，或按步骤 1.2 开 `--profile browser` |
| `INVALID_PARAM`，`details` 含 `profile: "Chrome154"`、`drift: 5` | 导入的 UA 版本高于内置指纹，drift 超出容差 | 用带 `Chrome/154.0.0.0` 的完整 UA 重新导入，并设 `language: "zh-CN"`、`timezone: "Asia/Shanghai"` |
| `403 FORBIDDEN_SCOPE` | Key 缺少 `douyin:read`；或拿只读 Key 调了 `/api/v1/admin/identities/import` | 重新签发带 `douyin:read` 的 Key；导入/管理操作改用管理员会话 `dtk_session` cookie |
| 预检 `missing_required` 含 `ttwid` | Cookie 不完整或没导出 `douyin.com` 的必需 Cookie | 重新在 `www.douyin.com` 登录后导出完整 Cookie |
| 预检 `authenticated: false` | 没带上 `sessionid` / `sid_guard` 等登录态 Cookie | 确认导出时已登录小号；只导游客 Cookie 也能用，但没有登录态能力 |
| 预检 `warnings` 出现 `logged_in_session` | 导入的是登录态 Cookie，等同账号密码 | 正常提示；确认是小号，记录 `expires_at`，到期前轮换 |
| 调 `/api/v1/douyin/video` 回 `NOT_FOUND` | 用了不存在的视频 id 做冒烟测试 | 改用 `GET /api/v1/douyin/trending` 或 `clip-distill doctor --json` |
| 调 `search/posts` 回 `UNSUPPORTED_CONTENT` | 抖音不支持搜索接口 | 不要用搜索做冒烟测试，改用 trending |
| `doctor` 里 `dtk_api_url` 连接失败 | 服务没启动、端口不对，或本机代理接管了 `127.0.0.1` | `docker compose -p dtk -f docker/compose.yml ps` 查状态，关代理后重试 |
| 浏览器容器一直不健康 | 镜像没按 Compose 构建 / 内存不足（`browser-rpc` 约 2.57 GiB） | 按步骤 1.2 用 `--profile browser build browser-rpc` 重建，调大内存或改用导入 Cookie |

---

## Agent 执行守则

1. 先问清用户要抓什么：只抓网页 / 公众号 / B 站，直接 `clip-distill fetch <url> --free --save`，**不要引导装 Docker 或 DTK**。
2. 用户要抓抖音时，先判断是否已有 DTK：让用户自己运行 `uv run clip-distill doctor --json`，把结果（不含密钥）贴回来；确认 `dtk_api_url` 与 `ready_modes`。
3. **不要让用户把管理员密码、API Key、Cookie 发进聊天框**。需要输入令牌、执行登录、生成密钥、导入 Cookie 的步骤，一律给用户可直接照抄的终端命令，让用户在自己的终端里执行。
4. 不要读取、打印或索要用户的 `.env`、`cookies.txt`、缓存目录；文档和回复中的示例一律写成占位符。
5. 自检按步骤 5 执行：优先 `/api/v1/douyin/trending` 与 `uv run clip-distill doctor --json`，不要用假 video id 或 `search/posts`。
6. 用户粘贴抖音分享口令时直接作为 `fetch` 参数传入（用引号包住），程序会自动抠链接；底层报错再让用户改用网页链接或「分享 → 复制链接」。
7. 给用户发需要亲自执行的终端命令前，先确认对方的系统与终端类型：Windows PowerShell 用户务必把文档中的 Bash 示例（`export`、`cat <<EOF`、`rm -f`、`curl`）转换成原生 PowerShell 语法（`$env:...`、`Set-Content`、`Remove-Item`、`curl.exe`），不要把 Bash 命令原样甩给 PowerShell 用户。
