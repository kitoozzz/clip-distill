"""网页与微信公众号提取：纯 trafilatura，零 ffmpeg、零 API Key。"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit

import httpx
import trafilatura

from clip_distill.cache import (
    read_meta_cache,
    read_text_cache,
    write_meta_cache,
    write_text_cache,
)
from clip_distill.config import Settings
from clip_distill.errors import E_NO_MEDIA, E_WECHAT_BLOCKED, ClipError
from clip_distill.models import ExtractResult

from .base import cache_dir

# 公众号被风控时的典型提示语，出现且拿不到正文区就判定为受限。
WECHAT_BLOCKED_HINTS = (
    "环境异常",
    "该内容已被发布者删除",
    "此内容因违规无法查看",
    "访问过于频繁",
    "该链接已过期",
)
MIN_BODY_LEN = 20
PREVIEW_CHARS = 300


def is_wechat_url(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == "mp.weixin.qq.com" or host.endswith(".weixin.qq.com")


def _wechat_fields(html: str) -> tuple[str, str]:
    title = ""
    author = ""
    if match := re.search(
        r"var msg_title = '([^']+)'|property=\"og:title\"\s+content=\"([^\"]+)\"", html
    ):
        title = (match.group(1) or match.group(2) or "").strip()
    if match := re.search(
        r'var nickname = htmlDecode\("([^"]*)"\)|id="js_author"[^>]*>\s*([^<]+)', html
    ):
        author = (match.group(1) or match.group(2) or "").strip()
    return title, author


def extract_article(html: str, url: str) -> tuple[str, str, str]:
    """返回 (标题, 作者, 正文)；公众号受限时直接抛 E_WECHAT_BLOCKED。"""
    wechat = is_wechat_url(url)
    if (
        wechat
        and 'id="js_content"' not in html
        and any(hint in html for hint in WECHAT_BLOCKED_HINTS)
    ):
        raise ClipError(
            E_WECHAT_BLOCKED,
            "公众号页面受限或已删除（环境异常 / 违规 / 频繁访问）",
            "稍后重试，或在已登录的浏览器里打开该链接后再采集",
        )

    meta = trafilatura.extract_metadata(html)
    title = (meta.title or "").strip() if meta else ""
    author = (meta.author or "").strip() if meta else ""

    if wechat:
        wx_title, wx_author = _wechat_fields(html)
        title = wx_title or title
        author = wx_author or author

    text = trafilatura.extract(html, include_tables=True, favor_precision=True) or ""
    if len(text.strip()) < MIN_BODY_LEN * 2:
        text = trafilatura.extract(html, no_fallback=False) or ""
    fallback = (
        re.search(r'id="js_content"[^>]*>(.*?)</div>\s*<script', html, re.DOTALL)
        if len(text.strip()) < MIN_BODY_LEN * 2 and wechat
        else None
    )
    if fallback:
        text = re.sub(
            r"\n{3,}", "\n\n", re.sub(r"<[^>]+>", "\n", fallback.group(1))
        ).strip()

    if len(text.strip()) < MIN_BODY_LEN:
        raise ClipError(
            E_NO_MEDIA,
            "未提取到有效网页正文",
            "确认链接是公开文章页，或在浏览器里打开后复制正文再采集",
        )
    return title or url[:80], author, text.strip()


class WebExtractor:
    """普通公开网页与公众号共用一套逻辑，平台名按 host 区分。"""

    name = "web"

    def can_handle(self, target: str) -> bool:
        return target.startswith(("http://", "https://"))

    async def extract(
        self,
        target: str,
        *,
        preview: bool,
        free_only: bool,
        settings: Settings,
        client: httpx.AsyncClient,
    ) -> ExtractResult:
        url = target.strip()
        platform = "wechat" if is_wechat_url(url) else "web"
        source_key = f"{platform}:{hashlib.sha1(url.encode()).hexdigest()[:12]}"
        cdir = cache_dir(settings)

        if not preview and (cached := read_text_cache(cdir, source_key)):
            # 老纯文本缓存没有 `.meta.json`，标题与作者只能降级为空串，正文照旧可用。
            meta = read_meta_cache(cdir, source_key) or {}
            return ExtractResult(
                source_key=source_key,
                url=str(meta.get("url") or url),
                title=str(meta.get("title") or ""),
                author=str(meta.get("author") or ""),
                platform=platform,
                content_type="article",
                coverage="full",
                text=cached,
                cached=True,
                missing_reason=str(meta.get("missing_reason") or ""),
            )

        try:
            response = await client.get(url, follow_redirects=True, timeout=20)
            response.raise_for_status()
        except httpx.HTTPStatusError as err:
            if platform == "wechat" and err.response.status_code in (403, 404):
                raise ClipError(
                    E_WECHAT_BLOCKED,
                    f"公众号页面受限（HTTP {err.response.status_code}）",
                    "稍后重试，或在已登录的浏览器里打开该链接后再采集",
                ) from err
            raise ClipError(
                E_NO_MEDIA,
                f"网页抓取失败（HTTP {err.response.status_code}）: {url}",
                "确认链接可公开访问后重试",
            ) from err
        except httpx.HTTPError as err:
            raise ClipError(
                E_NO_MEDIA,
                f"网页抓取失败: {err}",
                "检查网络与链接是否有效后重试",
            ) from err

        title, author, text = extract_article(response.text, str(response.url))
        fields = {
            "source_key": source_key,
            "url": str(response.url),
            "title": title,
            "author": author,
            "platform": platform,
            "content_type": "article",
        }

        if preview:
            return ExtractResult(
                **fields,
                coverage="partial",
                description=text[:PREVIEW_CHARS],
                partial=True,
                missing_reason="预览模式仅获取标题与正文开头",
            )

        write_text_cache(cdir, source_key, text)
        write_meta_cache(
            cdir,
            source_key,
            {
                "title": title,
                "author": author,
                "url": fields["url"],
                "coverage": "full",
                "missing_reason": "",
            },
        )
        return ExtractResult(**fields, coverage="full", text=text)
