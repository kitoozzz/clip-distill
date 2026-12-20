"""配置加载与敏感信息脱敏。

配置全部来自环境变量（可选用 `.env` 文件预置），默认值对应 `.env.example`：
抓取公开网页与带字幕视频无需任何 API Key，其余项按需选填。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import find_dotenv, load_dotenv

# 本地目录默认值
DEFAULT_OUTPUT_DIR = "./notes"
DEFAULT_CACHE_DIR = "./cache"

# 各服务的默认地址与模型
DEFAULT_ASR_API_BASE = "https://api.siliconflow.cn/v1"
DEFAULT_ASR_MODEL = "FunAudioLLM/SenseVoiceSmall"
DEFAULT_ASR_CONCURRENCY = 4
DEFAULT_LLM_API_BASE = "https://api.deepseek.com/v1"
DEFAULT_LLM_MODEL = "deepseek-chat"
DEFAULT_SIYUAN_API_URL = "http://127.0.0.1:6806"

LOCAL_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1"})


def is_local_url(url: str) -> bool:
    """判断 URL 主机是否为回环地址，用于访问本机服务时跳过系统代理。"""
    try:
        hostname = urlsplit(str(url or "")).hostname
    except ValueError:
        return False
    return (hostname or "").lower() in LOCAL_HOSTNAMES


def default_user_env_path() -> Path:
    """工作区外的独立密钥文件路径，便于多个项目共用同一份本机凭据。"""
    return Path.home() / ".config" / "clip-distill" / ".env"


@dataclass
class Settings:
    """全部运行配置，字段与 `.env.example` 一一对应。"""

    # 1. 云端语音转录
    asr_api_base: str = DEFAULT_ASR_API_BASE
    asr_api_key: str = ""
    asr_model: str = DEFAULT_ASR_MODEL
    asr_concurrency: int = DEFAULT_ASR_CONCURRENCY

    # 2. 抖音自托管引擎
    dtk_api_url: str = ""
    dtk_api_key: str = ""
    dtk_identity_id: str = ""

    # 3. 批量提炼 LLM
    llm_api_base: str = DEFAULT_LLM_API_BASE
    llm_api_key: str = ""
    llm_model: str = DEFAULT_LLM_MODEL

    # 4. 思源笔记
    siyuan_api_url: str = DEFAULT_SIYUAN_API_URL
    siyuan_token: str = ""
    siyuan_notebook_id: str = ""

    # 5. 本地目录：笔记输出与临时缓存
    output_dir: Path = field(default_factory=lambda: Path(DEFAULT_OUTPUT_DIR))
    cache_dir: Path = field(default_factory=lambda: Path(DEFAULT_CACHE_DIR))

    # 6. B站字幕 Cookie（浏览器来源 / 导出的 cookies.txt 路径，二选一）
    ytdlp_cookies_from_browser: str = ""
    ytdlp_cookies_file: str = ""


def _env_str(name: str, default: str = "") -> str:
    """读一个字符串环境变量，未设置时用默认值，读到的值去掉首尾空白。"""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip()


def _env_int(name: str, default: int) -> int:
    """读一个整数环境变量，缺失或写错时退回默认值，不让启动直接崩。"""
    raw = _env_str(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_path(name: str, default: str) -> Path:
    """读一个路径环境变量，空值退回默认目录。"""
    return Path(_env_str(name, default) or default)


def load_settings(env_path: Path | None = None) -> Settings:
    """加载配置：可指定 `.env` 路径，缺省则依次找当前目录及上层的 `.env`
    和工作区外独立密钥文件。

    已存在的真实环境变量优先级更高，`.env` 只做兜底。
    """
    if env_path is not None:
        load_dotenv(env_path, override=False)
    else:
        found = find_dotenv(usecwd=True)
        if found:
            load_dotenv(found, override=False)
        user_env = default_user_env_path()
        if user_env.is_file():
            load_dotenv(user_env, override=False)

    return Settings(
        asr_api_base=_env_str("ASR_API_BASE", DEFAULT_ASR_API_BASE),
        asr_api_key=_env_str("ASR_API_KEY"),
        asr_model=_env_str("ASR_MODEL", DEFAULT_ASR_MODEL),
        asr_concurrency=_env_int("ASR_CONCURRENCY", DEFAULT_ASR_CONCURRENCY),
        dtk_api_url=_env_str("DTK_API_URL"),
        dtk_api_key=_env_str("DTK_API_KEY"),
        dtk_identity_id=_env_str("DTK_IDENTITY_ID"),
        llm_api_base=_env_str("LLM_API_BASE", DEFAULT_LLM_API_BASE),
        llm_api_key=_env_str("LLM_API_KEY"),
        llm_model=_env_str("LLM_MODEL", DEFAULT_LLM_MODEL),
        siyuan_api_url=_env_str("SIYUAN_API_URL", DEFAULT_SIYUAN_API_URL),
        siyuan_token=_env_str("SIYUAN_TOKEN"),
        siyuan_notebook_id=_env_str("SIYUAN_NOTEBOOK_ID"),
        output_dir=_env_path("OUTPUT_DIR", DEFAULT_OUTPUT_DIR),
        cache_dir=_env_path("CACHE_DIR", DEFAULT_CACHE_DIR),
        ytdlp_cookies_from_browser=_env_str("YTDLP_COOKIES_FROM_BROWSER"),
        ytdlp_cookies_file=_env_str("YTDLP_COOKIES_FILE"),
    )


# 脱敏规则：只保留字段名前缀，值一律换成 ***，避免日志泄漏凭据
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)([A-Za-z0-9._\-]{6,})")
# 常见鉴权头 "Authorization: sk-xxxx"
_SK_RE = re.compile(r"\bsk-[A-Za-z0-9_\-]{4,}")
# 抖音 DTK v5 的 Key：dtk_ 前缀
_DTK_RE = re.compile(r"\bdtk_[A-Za-z0-9_\-]{4,}")
# 思源鉴权头 "Authorization: Token xxxx" 或裸 "Token xxxx"
_TOKEN_HEADER_RE = re.compile(r"(?i)\b(token\s+)([A-Za-z0-9._\-]{6,})")
# key=value / key: value 形式（API Key、token、secret、password）
_KV_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|token|secret|password)"
    r"(\s*[=:]\s*)([^\s&,;\"']+)"
)
# Cookie 整行：值可能包含多个分号分隔的键值对，整段盖掉
_COOKIE_RE = re.compile(r"(?i)\b(cookie|set-cookie)(\s*:\s*)(.+)")


def redact_secret(text: str) -> str:
    """隐藏文本里的 Bearer Token、API Key 与 Cookie 值，供日志和错误信息使用。"""
    if not text:
        return text

    result = _COOKIE_RE.sub(r"\1\2***", text)
    result = _BEARER_RE.sub(r"\1***", result)
    result = _TOKEN_HEADER_RE.sub(r"\1***", result)
    result = _DTK_RE.sub("dtk_***", result)
    result = _SK_RE.sub("sk-***", result)
    result = _KV_RE.sub(r"\1\2***", result)
    return result
