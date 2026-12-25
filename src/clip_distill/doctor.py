"""环境体检：把能力分成「基础免费」「Cookie 与音视频增强」「付费自动化与思源」三档。

缺可选项只标 warn / missing，绝不因此判定整个环境不可用。
所有 check 都是「一条能力 + 一句人话 + 一条可照抄的修复命令」。
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from clip_distill.config import Settings, is_local_url, redact_secret
from clip_distill.errors import (
    E_COOKIE_INVALID,
    E_COOKIE_LOCKED,
    E_FFMPEG_MISSING,
    E_SIYUAN_OFFLINE,
)

TIER_BASE = "base"
TIER_MEDIA = "media"
TIER_PAID = "paid"

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_MISSING = "missing"

MODE_LABELS: dict[str, str] = {
    "free_web": "网页/公众号免费采集",
    "prompt_export": "提示词导出（粘贴给网页版 AI）",
    "free_subtitle_video": "带字幕视频采集",
    "asr_transcribe": "无字幕视频语音转录",
    "llm_distill": "批量 LLM 提炼",
    "douyin_engine": "抖音自托管引擎采集",
    "siyuan_push": "思源笔记推送",
}

TIER_TITLES: tuple[tuple[str, str], ...] = (
    (TIER_BASE, "基础免费采集（必需）"),
    (TIER_MEDIA, "可选增强 - Cookie 与音视频"),
    (TIER_PAID, "可选增强 - 付费自动化与思源插件"),
)

BROWSER_COOKIE_WARNING = (
    "运行时浏览器可能锁库（Cookie 数据库被独占），采集会随机失败；"
    "建议导出 cookies.txt 后改用 YTDLP_COOKIES_FILE"
)


def _text(settings: Settings | None, attr: str, env: str, default: str = "") -> str:
    """先读 Settings 字段，再退回同名环境变量；空串视为未配置。"""
    value = getattr(settings, attr, None) if settings is not None else None
    if value is None or str(value).strip() == "":
        value = os.getenv(env, default)
    return str(value or "").strip()


def _check(
    name: str,
    label: str,
    tier: str,
    status: str,
    required_for: str,
    detail: str,
    fix_hint: str = "",
    error_code: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "name": name,
        "label": label,
        "tier": tier,
        "status": status,
        "required_for": required_for,
        "detail": detail,
        "fix_hint": fix_hint,
    }
    if error_code:
        item["error_code"] = error_code
    return item


def _check_python() -> dict[str, Any]:
    version = sys.version_info
    ok = version >= (3, 11)
    detail = f"{version.major}.{version.minor}.{version.micro}"
    if ok:
        return _check("python_version", "Python 版本", TIER_BASE, STATUS_OK, "基础免费采集", detail)
    return _check(
        "python_version",
        "Python 版本",
        TIER_BASE,
        STATUS_MISSING,
        "基础免费采集",
        f"{detail}（需要 3.11 及以上）",
        "安装 Python 3.11+ 后重建虚拟环境：uv python install 3.11 再 uv sync",
        "E_PYTHON_VERSION",
    )


def _check_output_dir(settings: Settings | None) -> tuple[dict[str, Any], Path]:
    raw = _text(settings, "output_dir", "OUTPUT_DIR", "./notes")
    path = Path(raw).expanduser()
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".clip_doctor_", suffix=".tmp"):
            pass
    except OSError as exc:
        return (
            _check(
                "output_dir",
                "输出目录可写",
                TIER_BASE,
                STATUS_MISSING,
                "基础免费采集",
                f"{path} 不可写：{redact_secret(str(exc))}",
                "在 ~/.config/clip-distill/.env 里改 OUTPUT_DIR 到有写权限的目录，例如 OUTPUT_DIR=./notes",
                "E_OUTPUT_DIR",
            ),
            path,
        )
    return (
        _check("output_dir", "输出目录可写", TIER_BASE, STATUS_OK, "基础免费采集", f"{path} 可写"),
        path,
    )


def _check_ffmpeg() -> dict[str, Any]:
    exe = shutil.which("ffmpeg")
    if exe:
        return _check("ffmpeg", "ffmpeg", TIER_MEDIA, STATUS_OK, "仅无字幕视频转录", f"已找到：{exe}")
    return _check(
        "ffmpeg",
        "ffmpeg",
        TIER_MEDIA,
        STATUS_MISSING,
        "仅无字幕视频转录",
        "PATH 中没有 ffmpeg，抽音与切分会被跳过",
        "Windows 执行 winget install Gyan.FFmpeg（或 choco install ffmpeg），装完重开终端",
        E_FFMPEG_MISSING,
    )


def _check_ytdlp() -> dict[str, Any]:
    if find_spec("yt_dlp") is not None:
        return _check("yt_dlp", "yt-dlp", TIER_MEDIA, STATUS_OK, "视频类目标（含带字幕视频）", "已安装")
    return _check(
        "yt_dlp",
        "yt-dlp",
        TIER_MEDIA,
        STATUS_MISSING,
        "视频类目标（含带字幕视频）",
        "未安装 yt-dlp，视频链接无法解析",
        "在项目目录执行 uv sync 或 uv add yt-dlp",
        "E_YTDLP_MISSING",
    )


def _check_cookies_file(settings: Settings | None) -> dict[str, Any]:
    raw = _text(settings, "ytdlp_cookies_file", "YTDLP_COOKIES_FILE")
    if not raw:
        return _check(
            "ytdlp_cookies_file",
            "cookies.txt",
            TIER_MEDIA,
            STATUS_MISSING,
            "B站/需登录才能取到的内容",
            "未配置 YTDLP_COOKIES_FILE，只能抓公开页面",
            "用浏览器插件导出 Netscape 格式 cookies.txt，再在 ~/.config/clip-distill/.env 写 YTDLP_COOKIES_FILE=./cookies.txt",
        )
    path = Path(raw).expanduser()
    if not path.is_file():
        return _check(
            "ytdlp_cookies_file",
            "cookies.txt",
            TIER_MEDIA,
            STATUS_MISSING,
            "B站/需登录才能取到的内容",
            f"文件不存在：{path}",
            f"重新导出 cookies.txt 到 {path}，或修正 ~/.config/clip-distill/.env 里的 YTDLP_COOKIES_FILE",
            E_COOKIE_INVALID,
        )
    if not os.access(path, os.R_OK):
        return _check(
            "ytdlp_cookies_file",
            "cookies.txt",
            TIER_MEDIA,
            STATUS_MISSING,
            "B站/需登录才能取到的内容",
            f"文件存在但不可读：{path}",
            "检查文件权限，或让运行用户对 cookies.txt 至少有读权限",
            E_COOKIE_INVALID,
        )
    return _check(
        "ytdlp_cookies_file",
        "cookies.txt",
        TIER_MEDIA,
        STATUS_OK,
        "B站/需登录才能取到的内容",
        f"{path} 可读（{path.stat().st_size} 字节）",
    )


def _check_cookies_browser(settings: Settings | None) -> dict[str, Any]:
    raw = _text(settings, "ytdlp_cookies_from_browser", "YTDLP_COOKIES_FROM_BROWSER").lower()
    if not raw:
        return _check(
            "ytdlp_cookies_from_browser",
            "浏览器 Cookie 来源",
            TIER_MEDIA,
            STATUS_MISSING,
            "B站/需登录才能取到的内容",
            "未配置 YTDLP_COOKIES_FROM_BROWSER",
            "推荐导出 cookies.txt 后改用 YTDLP_COOKIES_FILE；"
            "Windows 上不要把 YTDLP_COOKIES_FROM_BROWSER 设为 chrome（会报锁库）",
        )
    if raw in {"chrome", "chromium", "edge", "brave"}:
        return _check(
            "ytdlp_cookies_from_browser",
            "浏览器 Cookie 来源",
            TIER_MEDIA,
            STATUS_WARN,
            "B站/需登录才能取到的内容",
            f"已配置从 {raw} 读取 Cookie；{BROWSER_COOKIE_WARNING}",
            "先完全关闭浏览器再跑；长期使用请导出 cookies.txt 并改用 YTDLP_COOKIES_FILE",
            E_COOKIE_LOCKED,
        )
    return _check(
        "ytdlp_cookies_from_browser",
        "浏览器 Cookie 来源",
        TIER_MEDIA,
        STATUS_OK,
        "B站/需登录才能取到的内容",
        f"从 {raw} 读取 Cookie",
    )


def _check_key(
    name: str,
    label: str,
    env: str,
    required_for: str,
    settings: Settings | None,
    fix_hint: str,
) -> dict[str, Any]:
    if _text(settings, name, env):
        return _check(name, label, TIER_PAID, STATUS_OK, required_for, "已配置")
    return _check(name, label, TIER_PAID, STATUS_MISSING, required_for, f"未配置 {env}", fix_hint)


def _check_siyuan(settings: Settings | None) -> list[dict[str, Any]]:
    token = _text(settings, "siyuan_token", "SIYUAN_TOKEN")
    notebook = _text(settings, "siyuan_notebook_id", "SIYUAN_NOTEBOOK_ID")

    if token:
        token_check = _check(
            "siyuan_token", "SIYUAN_TOKEN", TIER_PAID, STATUS_OK, "思源笔记推送", "已配置"
        )
    else:
        token_check = _check(
            "siyuan_token",
            "SIYUAN_TOKEN",
            TIER_PAID,
            STATUS_MISSING,
            "思源笔记推送",
            "未配置 SIYUAN_TOKEN，只存本地 Markdown",
            "思源里打开 设置 - 关于 - API token，复制到 ~/.config/clip-distill/.env 的 SIYUAN_TOKEN",
        )

    if notebook:
        notebook_check = _check(
            "siyuan_notebook_id",
            "SIYUAN_NOTEBOOK_ID",
            TIER_PAID,
            STATUS_OK,
            "思源笔记推送",
            "已配置",
        )
    else:
        notebook_check = _check(
            "siyuan_notebook_id",
            "SIYUAN_NOTEBOOK_ID",
            TIER_PAID,
            STATUS_MISSING,
            "思源笔记推送",
            "未配置 SIYUAN_NOTEBOOK_ID，推送时不知道写进哪个笔记本",
            "在思源里右键目标笔记本 - 设置 - 复制 ID，写入 ~/.config/clip-distill/.env 的 SIYUAN_NOTEBOOK_ID",
        )

    if not token:
        api_check = _check(
            "siyuan_api",
            "思源接口连通性",
            TIER_PAID,
            STATUS_MISSING,
            "思源笔记推送",
            "未配置 token，跳过连通性探测",
            "先在 ~/.config/clip-distill/.env 填 SIYUAN_TOKEN；本地思源默认地址 SIYUAN_API_URL=http://127.0.0.1:6806",
        )
        return [token_check, notebook_check, api_check]

    base = _text(settings, "siyuan_api_url", "SIYUAN_API_URL", "http://127.0.0.1:6806")
    url = base.rstrip("/") + "/api/notebook/lsNotebooks"
    headers = {"Authorization": f"Token {token}"}
    try:
        resp = httpx.post(
            url,
            headers=headers,
            json={},
            timeout=2.0,
            trust_env=not is_local_url(url),
        )
    except (httpx.HTTPError, httpx.InvalidURL, OSError) as exc:  # 连不上只提醒，不让体检崩掉
        api_check = _check(
            "siyuan_api",
            "思源接口连通性",
            TIER_PAID,
            STATUS_WARN,
            "思源笔记推送",
            f"{base} 连接失败（{type(exc).__name__}），思源可能没启动或端口不同",
            "启动思源笔记客户端或 Docker 容器，并确认 ~/.config/clip-distill/.env 的 SIYUAN_API_URL",
            E_SIYUAN_OFFLINE,
        )
        return [token_check, notebook_check, api_check]

    if resp.status_code >= 400:
        api_check = _check(
            "siyuan_api",
            "思源接口连通性",
            TIER_PAID,
            STATUS_WARN,
            "思源笔记推送",
            f"{base} 有响应但返回 HTTP {resp.status_code}，token 可能无效",
            "在思源 设置 - 关于 里重新复制 API token 到 ~/.config/clip-distill/.env 的 SIYUAN_TOKEN",
            E_SIYUAN_OFFLINE,
        )
    else:
        api_check = _check(
            "siyuan_api",
            "思源接口连通性",
            TIER_PAID,
            STATUS_OK,
            "思源笔记推送",
            f"{base} 可连通（{resp.status_code}）",
        )
    return [token_check, notebook_check, api_check]


def _dtk_error_fields(resp: httpx.Response) -> tuple[str, str]:
    """从 DTK 响应体里尽量解析业务错误码与信息，并脱敏。"""
    try:
        payload = resp.json()
    except ValueError:
        return "", ""
    if not isinstance(payload, dict):
        return "", ""

    code = ""
    message = ""
    error = payload.get("error")
    if isinstance(error, dict):
        code = str(error.get("code") or error.get("type") or "").strip()
        message = str(
            error.get("message") or error.get("detail") or error.get("msg") or ""
        ).strip()
    elif isinstance(error, str):
        message = error.strip()
    detail = payload.get("detail")
    if isinstance(detail, dict):
        code = code or str(detail.get("code") or "").strip()
        message = message or str(
            detail.get("message") or detail.get("msg") or detail.get("detail") or ""
        ).strip()
    elif isinstance(detail, str):
        detail_text = detail.strip()
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", detail_text):
            code = code or detail_text
        else:
            message = message or detail_text
    code = code or str(payload.get("code") or payload.get("error_code") or "").strip()
    message = message or str(
        payload.get("message") or payload.get("msg") or payload.get("reason") or ""
    ).strip()
    return redact_secret(code), redact_secret(message)


def _asr_probe_urls(base: str) -> list[str]:
    """本地语音服务的轻量探活地址，兼容 /v1 结尾与根地址两种写法。"""
    root = base.rstrip("/")
    if root.endswith("/v1"):
        return [f"{root}/models", f"{root[:-3]}/health", f"{root}/health"]
    return [f"{root}/health", f"{root}/v1/models", f"{root}/models"]


def _check_asr(settings: Settings | None) -> dict[str, Any]:
    """检查语音识别：本机地址真实探活，云端地址检查 Key 是否配置。"""
    base = _text(settings, "asr_api_base", "ASR_API_BASE", "https://api.siliconflow.cn/v1")
    required_for = "无字幕视频与本地音视频转录"
    if not is_local_url(base):
        return _check_key(
            "asr_api_key",
            "ASR_API_KEY",
            "ASR_API_KEY",
            required_for,
            settings,
            "到语音转录服务商后台创建密钥，写入 ~/.config/clip-distill/.env 的 ASR_API_KEY；"
            "若改用本地免费语音模型，把 ASR_API_BASE 设为 http://127.0.0.1:<端口>/v1 即可免密钥",
        )

    last_exc: Exception | None = None
    responded: tuple[str, int] | None = None
    for url in _asr_probe_urls(base):
        try:
            resp = httpx.get(url, timeout=2.0, trust_env=False)
        except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError) as exc:
            last_exc = exc
            continue
        if resp.status_code < 400:
            return _check(
                "asr_api_key",
                "本地语音识别",
                TIER_MEDIA,
                STATUS_OK,
                required_for,
                f"本地语音服务可用（{url}，HTTP {resp.status_code}）",
            )
        if responded is None or resp.status_code < responded[1]:
            responded = (url, resp.status_code)

    if responded is not None:
        url, status = responded
        return _check(
            "asr_api_key",
            "本地语音识别",
            TIER_MEDIA,
            STATUS_WARN,
            required_for,
            f"本地语音服务有响应但返回 HTTP {status}（{url}），服务可能未就绪或端口/路径不对",
            "确认本机语音识别服务已完成启动，并核对 ~/.config/clip-distill/.env 的 ASR_API_BASE；"
            "若想改用云端服务，把 ASR_API_BASE 改为服务商地址并填写 ASR_API_KEY",
        )

    reason = type(last_exc).__name__ if last_exc is not None else "连接失败"
    return _check(
        "asr_api_key",
        "本地语音识别",
        TIER_MEDIA,
        STATUS_WARN,
        required_for,
        f"本地语音服务未启动或不可达（{base}，{reason}）",
        "启动本机语音识别服务（重启电脑后需要重新启动），并确认 "
        "~/.config/clip-distill/.env 的 ASR_API_BASE 指向正确的本机服务地址",
    )


def _dtk_scope_summary(probe_url: str, headers: dict[str, str]) -> str:
    """best-effort 查询 /api/v1/auth/me 解析 scopes，失败或非 200 一律静默跳过。"""
    parts = urlsplit(probe_url)
    if not (parts.scheme and parts.netloc):
        return ""
    me_url = f"{parts.scheme}://{parts.netloc}/api/v1/auth/me"
    try:
        resp = httpx.get(
            me_url,
            headers=headers,
            timeout=2.0,
            trust_env=not is_local_url(me_url),
        )
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
        return ""
    if resp.status_code != 200:
        return ""
    try:
        payload = resp.json()
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    raw_scopes = payload.get("scopes")
    data = payload.get("data")
    if raw_scopes is None and isinstance(data, dict):
        raw_scopes = data.get("scopes")
        if raw_scopes is None and isinstance(data.get("user"), dict):
            raw_scopes = data["user"].get("scopes")
    if not isinstance(raw_scopes, list):
        return ""
    scopes = {str(item).strip() for item in raw_scopes if str(item).strip()}
    if "identity:manage" in scopes or "admin" in scopes:
        return "支持公开视频与收藏夹"
    return "仅支持公开视频（查收藏夹需补 identity:manage 权限）"


def _check_dtk(settings: Settings | None) -> dict[str, Any]:
    """探测 DTK_API_URL：未配置提示按手册搭建，已配置则做真实连通性与鉴权检查。"""
    url = _text(settings, "dtk_api_url", "DTK_API_URL")
    if not url:
        return _check(
            "dtk_api_url",
            "DTK_API_URL",
            TIER_MEDIA,
            STATUS_MISSING,
            "抖音自托管引擎采集",
            "未配置 DTK_API_URL（网页/公众号/B站零 Docker 可直接用；抓抖音必配 DTK）",
            "按 docs/dtk-setup.md 启动 Douyin_TikTok_Download_API（Docker 优先），"
            "初始化并签发 Key 后写入 ~/.config/clip-distill/.env 的 DTK_API_URL 与 DTK_API_KEY",
        )

    token = _text(settings, "dtk_api_key", "DTK_API_KEY")
    probe_url = url
    headers: dict[str, str] | None = None
    if token:
        parts = urlsplit(url)
        if parts.scheme and parts.netloc:
            probe_url = f"{parts.scheme}://{parts.netloc}/api/v1/douyin/trending"
        headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = httpx.get(
            probe_url,
            headers=headers,
            timeout=2.0,
            trust_env=not is_local_url(probe_url),
        )
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError) as exc:
        return _check(
            "dtk_api_url",
            "DTK_API_URL",
            TIER_MEDIA,
            STATUS_WARN,
            "抖音自托管引擎采集",
            f"{url} 连接失败（{type(exc).__name__}）：{redact_secret(str(exc))}",
            "启动 Douyin_TikTok_Download_API（推荐 Docker 一键启动或源码运行），"
            "并核对 ~/.config/clip-distill/.env 的 DTK_API_URL",
        )

    code, reason = _dtk_error_fields(resp)
    haystack = f"{code} {reason}".lower()
    if resp.status_code == 401 or "unauthenticated" in haystack:
        return _check(
            "dtk_api_url",
            "DTK_API_URL",
            TIER_MEDIA,
            STATUS_WARN,
            "抖音自托管引擎采集",
            f"{url} DTK 鉴权失败（401 UNAUTHENTICATED）：可能是实例未初始化管理员账号，"
            "或 DTK_API_KEY 无效/过期",
            "按 docs/dtk-setup.md 完成管理员账号初始化并签发/更新 DTK_API_KEY 后重试",
        )

    if "identity_pool_exhausted" in haystack:
        return _check(
            "dtk_api_url",
            "DTK_API_URL",
            TIER_MEDIA,
            STATUS_WARN,
            "抖音自托管引擎采集",
            f"{url} DTK 身份池为空（IDENTITY_POOL_EXHAUSTED），"
            "未开启 browser profile 时不会自动恢复",
            "按 docs/dtk-setup.md 导入小号 Cookie，或开启 browser profile 后重试",
        )

    if resp.status_code >= 500:
        return _check(
            "dtk_api_url",
            "DTK_API_URL",
            TIER_MEDIA,
            STATUS_WARN,
            "抖音自托管引擎采集",
            f"{url} 有响应但返回 HTTP {resp.status_code}，服务端异常",
            "启动 Douyin_TikTok_Download_API（推荐 Docker 一键启动或源码运行），"
            "并核对 ~/.config/clip-distill/.env 的 DTK_API_URL",
        )

    if resp.status_code >= 400:
        detail = f"{url} 有响应但返回 HTTP {resp.status_code}"
        if code or reason:
            detail += f"（{code or reason}）"
        return _check(
            "dtk_api_url",
            "DTK_API_URL",
            TIER_MEDIA,
            STATUS_WARN,
            "抖音自托管引擎采集",
            detail,
            "按 docs/dtk-setup.md 核对 DTK_API_URL 的接口路径、Key 权限范围与登录态 Cookie 后重试",
        )

    detail = f"{url} 可连通（HTTP {resp.status_code}）"
    if token and headers:
        scope_note = _dtk_scope_summary(probe_url, headers)
        if scope_note:
            detail += f"；{scope_note}"
    return _check(
        "dtk_api_url",
        "DTK_API_URL",
        TIER_MEDIA,
        STATUS_OK,
        "抖音自托管引擎采集",
        detail,
    )


def run_doctor(settings: Settings | None = None) -> dict[str, Any]:
    """跑完所有检查，返回可直接 json.dumps 的报告。"""
    python_check = _check_python()
    output_check, output_path = _check_output_dir(settings)
    ffmpeg_check = _check_ffmpeg()
    ytdlp_check = _check_ytdlp()
    cookies_file_check = _check_cookies_file(settings)
    cookies_browser_check = _check_cookies_browser(settings)
    asr_check = _check_asr(settings)
    llm_check = _check_key(
        "llm_api_key",
        "LLM_API_KEY",
        "LLM_API_KEY",
        "批量提炼",
        settings,
        "到模型服务商后台创建密钥，写入 ~/.config/clip-distill/.env 的 LLM_API_KEY",
    )
    dtk_check = _check_dtk(settings)
    siyuan_checks = _check_siyuan(settings)

    checks: list[dict[str, Any]] = [
        python_check,
        output_check,
        ffmpeg_check,
        ytdlp_check,
        cookies_file_check,
        cookies_browser_check,
        asr_check,
        llm_check,
        dtk_check,
        *siyuan_checks,
    ]
    status = {item["name"]: item["status"] for item in checks}

    def usable(*names: str) -> bool:
        return all(status.get(name) == STATUS_OK for name in names)

    ready_modes: list[str] = []
    if usable("python_version", "output_dir"):
        ready_modes += ["free_web", "prompt_export"]
    if usable("yt_dlp"):
        ready_modes.append("free_subtitle_video")
    if usable("yt_dlp", "ffmpeg", "asr_api_key"):
        ready_modes.append("asr_transcribe")
    if usable("llm_api_key"):
        ready_modes.append("llm_distill")
    if usable("dtk_api_url"):
        ready_modes.append("douyin_engine")
    if usable("siyuan_token", "siyuan_notebook_id", "siyuan_api"):
        ready_modes.append("siyuan_push")

    required_ok = usable("python_version", "output_dir")
    return {
        "ok": required_ok,
        "python_version": python_check["detail"].split("（")[0],
        "platform": sys.platform,
        "output_dir": str(output_path),
        "ready_modes": ready_modes,
        "unavailable_modes": [mode for mode in MODE_LABELS if mode not in ready_modes],
        "checks": checks,
    }


def format_doctor_report(report: dict[str, Any]) -> str:
    """把报告渲染成人类可读的纯文本（无 emoji、无 ANSI 颜色）。"""
    lines: list[str] = [
        "Clip-Distill 环境体检",
        "=" * 44,
        (
            f"运行环境: Python {report.get('python_version', '未知')}"
            f" ({report.get('platform', sys.platform)})"
        ),
        f"输出目录: {report.get('output_dir', '未知')}",
        "",
    ]

    checks = report.get("checks") or []
    for tier, title in TIER_TITLES:
        items = [item for item in checks if item.get("tier") == tier]
        if not items:
            continue
        lines.append(f"[{title}]")
        for item in items:
            label = item.get("label", item.get("name", ""))
            status = item.get("status", STATUS_MISSING)
            lines.append(f"  [{status}] {label}: {item.get('detail', '')}")
            if item.get("status") == STATUS_OK:
                continue
            lines.append(f"        影响能力: {item.get('required_for', '')}")
            if item.get("fix_hint"):
                lines.append(f"        修复: {item['fix_hint']}")
            if item.get("error_code"):
                lines.append(f"        错误码: {item['error_code']}")
        lines.append("")

    labels = MODE_LABELS
    ready = [labels.get(mode, mode) for mode in report.get("ready_modes") or []]
    pending = [labels.get(mode, mode) for mode in report.get("unavailable_modes") or []]

    lines.append("摘要")
    lines.append("  现在就能用: " + ("、".join(ready) if ready else "无"))
    if pending:
        lines.append("  补齐可选装配后可用: " + "、".join(pending))
    if report.get("ok"):
        lines.append("  结论: 基础免费采集可用，现在就能抓文章。")
    else:
        lines.append("  结论: 必需项未通过，按上面的修复步骤补齐后重跑 doctor。")
    return "\n".join(lines)
