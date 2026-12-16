"""抖音提取：DTK 自托管服务优先，空媒体降级 yt-dlp，直链下载必须带 Referer。"""
from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from clip_distill.cache import read_text_cache, write_text_cache
from clip_distill.config import Settings, is_local_url, redact_secret
from clip_distill.errors import E_DOUYIN_403, E_NO_MEDIA, ClipError
from clip_distill.models import ExtractResult

from .base import (
    DEFAULT_HEADERS,
    build_ydl_opts,
    cache_dir,
    download_media_async,
    extract_info_async,
    transcribe_media_with_meta,
)

DOMAINS = ("douyin.com", "iesdouyin.com", "v.douyin.com")
# 抖音 CDN 防盗链：不带 UA / Referer 直接 403。
DL_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.douyin.com/",
}
AUDIO_ONLY_NOTE = "仅获取音频，未分析视频画面"
PREVIEW_CHARS = 300
_AWEME_PATH_RE = re.compile(r"/(?:video|note|slides)/(\d{8,})")
_AWEME_PARAM_RE = re.compile(r"(?:aweme_id|item_id|modal_id)=(\d{8,})")
_DOUYIN_HOST_RE = r"(?:[A-Za-z0-9-]+\.)*(?:douyin\.com|iesdouyin\.com)"
_DOUYIN_URL_RE = re.compile(
    rf"https?://{_DOUYIN_HOST_RE}(?![A-Za-z0-9.-])(?::\d+)?"
    r"(?:[/?#][A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]*)?",
    re.IGNORECASE,
)
_URL_TRAILING_PUNCT = ".,;:!?)]}"
_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _can_override_trust_env(client: object) -> bool:
    """只有真实 httpx 客户端才按 DTK 地址重建；测试替身等自定义客户端保持原样。"""
    if not isinstance(client, _REAL_ASYNC_CLIENT):
        return False
    return not isinstance(getattr(client, "_transport", None), httpx.MockTransport)


def _aweme_from_url(text: str) -> str:
    """从链接里直接抠 aweme_id；抠不到返回空串。"""
    for pattern in (_AWEME_PATH_RE, _AWEME_PARAM_RE):
        if match := pattern.search(text):
            return match.group(1)
    return ""


def _extract_douyin_url(text: str) -> str:
    """从整段抖音分享口令里抠出纯 http(s) 链接；找不到返回空串。"""
    if not text:
        return ""
    match = _DOUYIN_URL_RE.search(str(text))
    if match is None:
        return ""
    return match.group(0).rstrip(_URL_TRAILING_PUNCT)


def _url_of(value: Any) -> str | None:
    if isinstance(value, str):
        return value if value.startswith("http") else None
    if isinstance(value, list):
        return next((url for item in value if (url := _url_of(item))), None)
    if isinstance(value, dict):
        keys = (
            "video_no_watermark", "no_watermark_url", "play_url", "download_url",
            "url", "urls", "url_list", "play_addr", "video", "audio",
        )
        for key in keys:
            if url := _url_of(value.get(key)):
                return url
    return None


def _pick(payload: dict[str, Any], from_api: bool = False) -> dict[str, Any]:
    """把手感各异的 DTK / yt-dlp 返回压成统一字段。"""
    data = payload.get("data") or payload
    data = data.get("result") or data
    author = data.get("author")
    if isinstance(author, dict):
        author = (
            author.get("nickname")
            or author.get("display_name")
            or author.get("name")
            or author.get("unique_id")
        )
    author = author or data.get("uploader") or ""
    duration = (
        data.get("duration")
        or data.get("duration_ms")
        or (data.get("video") or {}).get("duration")
        or (data.get("media") or {}).get("duration")
        or 0
    )
    media = next(
        (
            url
            for key in ("media", "video", "nwm_video_url", "video_url", "audio")
            if (url := _url_of(data.get(key)))
        ),
        None,
    )
    try:
        number = float(duration)
        seconds = round(number / 1000) if from_api and number > 1000 else int(number)
    except (TypeError, ValueError):
        seconds = 0
    return {
        "id": str(data.get("aweme_id") or data.get("id") or ""),
        "title": str(data.get("caption") or data.get("desc") or data.get("title") or "").strip(),
        "author": str(author).strip(),
        "duration": seconds,
        "media": media,
        "text": str(data.get("transcript") or data.get("subtitle") or "").strip(),
    }


def _short_reason(value: Any, limit: int = 200) -> str:
    """把错误字段压成单行短文本，非标量一律忽略。"""
    if value is None or isinstance(value, (dict, list)):
        return ""
    return " ".join(str(value).split())[:limit]


def _parse_dtk_error(response: httpx.Response) -> tuple[str, str]:
    """解析 DTK 错误响应里的业务错误码与信息，兼容多种字段并统一脱敏。"""
    payload: Any = None
    try:
        payload = response.json()
    except ValueError:
        payload = None

    code = ""
    message = ""
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            code = _short_reason(error.get("code")) or _short_reason(error.get("type"))
            message = (
                _short_reason(error.get("message"))
                or _short_reason(error.get("detail"))
                or _short_reason(error.get("msg"))
            )
        elif isinstance(error, str):
            error_text = _short_reason(error)
            if error_text and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", error_text):
                code = error_text
            else:
                message = error_text

        detail = payload.get("detail")
        if isinstance(detail, dict):
            code = code or _short_reason(detail.get("code"))
            message = (
                message
                or _short_reason(detail.get("message"))
                or _short_reason(detail.get("msg"))
                or _short_reason(detail.get("detail"))
            )
        elif detail is not None and not message:
            detail_text = _short_reason(detail)
            if not code and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", detail_text):
                code = detail_text
            else:
                message = detail_text

        code = (
            code
            or _short_reason(payload.get("code"))
            or _short_reason(payload.get("error_code"))
        )
        message = (
            message
            or _short_reason(payload.get("message"))
            or _short_reason(payload.get("msg"))
            or _short_reason(payload.get("reason"))
        )
    elif isinstance(payload, str):
        message = _short_reason(payload)

    if not message and payload is None:
        message = _short_reason(response.text)
    return redact_secret(code), redact_secret(message)


def _as_douyin_error(err: ClipError) -> ClipError:
    """yt-dlp / httpx 的原始 403 统一翻译成抖音专属错误码。"""
    if err.code == E_DOUYIN_403:
        return err
    if "403" in err.message:
        return ClipError(
            E_DOUYIN_403,
            f"抖音拒绝访问（403）: {err.message}",
            "配置 DTK_API_URL，或在已登录的浏览器里打开该链接后重试",
        )
    return err


async def _call_dtk(
    base_url: str, token: str, target: str, client: httpx.AsyncClient
) -> dict[str, Any]:
    base = base_url.rstrip("/")
    endpoint = base if urlsplit(base).path.strip("/") else (
        f"{base}{'/api/v1/douyin/video' if token else '/api/hybrid/video_data'}"
    )
    params = (
        {"url": target, "minimal": "false"}
        if "/api/hybrid/" in endpoint
        else {"url": target, "wait": "15"}
    )
    headers = {"Authorization": f"Bearer {token}"} if token else None

    # 共享 client 的 trust_env 在创建时就固定了，无法按目标地址切换；访问 DTK 时
    # 单独建一个客户端，本机地址跳过系统代理，远端地址保持正常走代理。
    dtk_client = client
    owns_client = False
    if _can_override_trust_env(client):
        dtk_client = httpx.AsyncClient(
            trust_env=not is_local_url(endpoint),
            follow_redirects=True,
            headers=DEFAULT_HEADERS,
        )
        owns_client = True

    try:
        try:
            response = await dtk_client.get(endpoint, params=params, headers=headers, timeout=30)
            response.raise_for_status()
        except httpx.HTTPStatusError as err:
            status = err.response.status_code
            code, reason = _parse_dtk_error(err.response)
            haystack = f"{code} {reason}".lower()
            if status == 401 or "unauthenticated" in haystack:
                raise ClipError(
                    E_DOUYIN_403,
                    "DTK 鉴权失败（401 UNAUTHENTICATED）：可能是实例未初始化管理员账号，"
                    "或 DTK_API_KEY 无效/过期",
                    "按 docs/dtk-setup.md 完成管理员账号初始化并签发/更新 DTK_API_KEY 后重试",
                ) from err
            if "identity_pool_exhausted" in haystack:
                raise ClipError(
                    E_NO_MEDIA,
                    "DTK 身份池为空（IDENTITY_POOL_EXHAUSTED），未开启 browser profile "
                    "时不会自动恢复",
                    "按 docs/dtk-setup.md 导入小号 Cookie，或开启 browser profile 后重试",
                ) from err
            if "invalid_param" in haystack or "drift" in haystack:
                raise ClipError(
                    E_NO_MEDIA,
                    "DTK 参数或 UA 指纹不匹配（INVALID_PARAM，注意 DTK 内置指纹最高到 "
                    "Chrome/154，容差 <= 2 个大版本）",
                    "按 docs/dtk-setup.md 导入 Cookie 时把 UA 设成 Chrome/154 后重试",
                ) from err
            if status in (401, 403):
                parts = [f"HTTP {status}"]
                if code:
                    parts.append(code)
                if reason and reason != code:
                    parts.append(reason)
                raise ClipError(
                    E_DOUYIN_403,
                    f"抖音接口拒绝访问（{'：'.join(parts)}）",
                    "检查 DTK_API_KEY 是否有效，或改用 yt-dlp 路径",
                ) from err
            detail = f"HTTP {status}"
            if code and reason and reason != code:
                detail = f"{detail} {code}：{reason}"
            elif code or reason:
                detail = f"{detail} {code or reason}"
            raise ClipError(
                E_NO_MEDIA,
                f"DTK 接口请求失败（{detail}）",
                "确认 DTK_API_URL 可用，或清空该项改用 yt-dlp",
            ) from err
        except httpx.HTTPError as err:
            raise ClipError(
                E_NO_MEDIA,
                f"DTK 接口不可用: {err}",
                "确认自托管服务已启动，或清空 DTK_API_URL 改用 yt-dlp",
            ) from err
        return _pick(response.json(), from_api=True)
    finally:
        if owns_client:
            await dtk_client.aclose()


async def _resolve_aweme_id(target: str, client: httpx.AsyncClient) -> str:
    """短链没有 ID：先 HEAD 跟踪重定向，再看 GET 的结果 URL，取不到就认命。"""
    for method in ("head", "get"):
        try:
            response = await getattr(client, method)(
                target, follow_redirects=True, timeout=15
            )
        except httpx.HTTPError:
            continue
        if found := _aweme_from_url(str(response.url)):
            return found
    return ""


async def _download_direct(
    media_url: str, dest_dir: Path, client: httpx.AsyncClient
) -> Path:
    try:
        response = await client.get(
            media_url, headers=DL_HEADERS, follow_redirects=True, timeout=180
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as err:
        if err.response.status_code == 403:
            raise ClipError(
                E_DOUYIN_403,
                "抖音媒体直链拒绝访问（403）",
                "配置 DTK_API_URL 获取新直链，或稍后重试",
            ) from err
        raise ClipError(
            E_NO_MEDIA,
            f"抖音媒体下载失败（HTTP {err.response.status_code}）",
            "换一条可公开访问的视频重试",
        ) from err
    except httpx.HTTPError as err:
        raise ClipError(
            E_NO_MEDIA,
            f"抖音媒体下载失败: {err}",
            "检查网络后重试",
        ) from err
    path = Path(dest_dir) / "media.mp4"
    path.write_bytes(response.content)
    return path


class DouyinExtractor:
    name = "douyin"

    def can_handle(self, target: str) -> bool:
        url = _extract_douyin_url(target) or target.strip()
        host = (urlsplit(url).hostname or "").lower()
        return any(
            host == domain or host.endswith("." + domain) for domain in DOMAINS
        )

    async def extract(
        self,
        target: str,
        *,
        preview: bool,
        free_only: bool,
        settings: Settings,
        client: httpx.AsyncClient,
    ) -> ExtractResult:
        target = _extract_douyin_url(target) or target.strip()
        opts = build_ydl_opts(settings)
        dtk_url = str(getattr(settings, "dtk_api_url", "") or "").strip()
        dtk_token = str(getattr(settings, "dtk_api_key", "") or "").strip()

        info: dict[str, Any] = {}
        dtk_error: ClipError | None = None
        if dtk_url:
            try:
                info = await _call_dtk(dtk_url, dtk_token, target, client)
            except ClipError as err:
                dtk_error = err

        dtk_has_info = any(info.values())
        need_fallback = (
            not dtk_has_info if preview else not (info.get("text") or info.get("media"))
        )
        if need_fallback:
            try:
                info = {
                    **_pick(await extract_info_async(target, opts)),
                    **{key: value for key, value in info.items() if value},
                }
            except ClipError as err:
                primary = _as_douyin_error(err)
                if dtk_error and primary.code != E_DOUYIN_403:
                    raise dtk_error from err
                raise primary from err

        aweme = _aweme_from_url(target) or str(info.get("id") or "").strip()
        if not aweme:
            aweme = await _resolve_aweme_id(target, client)
        fallback = hashlib.sha1(target.encode()).hexdigest()[:12]
        source_key = f"douyin:{aweme or fallback}"

        fields = {
            "source_key": source_key,
            "url": str(info.get("webpage_url") or target),
            "title": info.get("title") or target[:80],
            "author": info.get("author") or "",
            "platform": "douyin",
            "content_type": "video",
            "duration": int(info.get("duration") or 0),
        }

        if preview:
            return ExtractResult(
                **fields,
                coverage="partial",
                description=(info.get("title") or "")[:PREVIEW_CHARS],
                partial=True,
                missing_reason="预览模式仅获取标题与简介",
            )

        cdir = cache_dir(settings)
        if cached := read_text_cache(cdir, source_key):
            return ExtractResult(
                **fields,
                coverage="audio_only",
                text=cached,
                cached=True,
                missing_reason=AUDIO_ONLY_NOTE,
            )

        text = str(info.get("text") or "").strip()
        paid_service_used = ""  # 接口自带字幕/文案，全程不花钱
        with tempfile.TemporaryDirectory(prefix="clip_douyin_") as tmp:
            if not text:
                if info.get("media"):
                    media_path = await _download_direct(
                        str(info["media"]), Path(tmp), client
                    )
                else:
                    try:
                        media_path = await download_media_async(target, opts, Path(tmp))
                    except ClipError as err:
                        raise _as_douyin_error(err) from err
                text, paid_service_used = await transcribe_media_with_meta(
                    media_path, settings, client, free_only=free_only
                )

        if not text.strip():
            raise ClipError(
                E_NO_MEDIA,
                "抖音未拿到可转录的文本",
                "配置 DTK_API_URL（自托管服务）后重试，或换一条可访问的视频",
            )

        write_text_cache(cdir, source_key, text)
        return ExtractResult(
            **fields,
            coverage="audio_only",
            text=text,
            missing_reason=AUDIO_ONLY_NOTE,
            paid_service_used=paid_service_used,
        )
