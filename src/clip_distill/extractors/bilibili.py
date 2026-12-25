"""B站提取：字幕优先（免费），无字幕才下载音轨走 ASR。

关键修复：多 P 视频必须把分集号写进 `source_key`，否则第 2 P 会覆盖第 1 P 的缓存。
"""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

from clip_distill.cache import read_text_cache, write_text_cache
from clip_distill.config import Settings
from clip_distill.errors import E_NO_MEDIA, ClipError
from clip_distill.models import ExtractResult

from .base import (
    build_ydl_opts,
    cache_dir,
    download_media_async,
    extract_info_async,
    low_info_warnings,
    parse_subtitle_text,
    pick_subtitle_url,
    transcribe_media_with_meta,
)

AUDIO_ONLY_NOTE = "仅获取字幕/音频，未分析视频画面"
PREVIEW_CHARS = 300


async def transcribe_media(
    media_path: Path,
    settings: Settings,
    client: httpx.AsyncClient,
    *,
    free_only: bool,
) -> tuple[str, str]:
    """M1 兼容入口：老测试按这个名字打补丁，内部转发到带付费信息的版本。"""
    return await transcribe_media_with_meta(
        media_path, settings, client, free_only=free_only
    )


def _page_of(url: str) -> int:
    raw = (parse_qs(urlsplit(url).query).get("p") or [""])[0]
    return int(raw) if raw.isdigit() and int(raw) > 0 else 0


def page_of(info: dict, url: str) -> int:
    """URL 的 `?p=` 最可信；短链等场景退回 yt-dlp 给的 `playlist_index`。"""
    if page := _page_of(url):
        return page
    try:
        return max(1, int(info.get("playlist_index") or 1))
    except (TypeError, ValueError):
        return 1


class BilibiliExtractor:
    name = "bilibili"

    def can_handle(self, target: str) -> bool:
        host = (urlsplit(target).hostname or "").lower()
        return any(
            host == domain or host.endswith("." + domain)
            for domain in ("bilibili.com", "b23.tv")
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
        opts = build_ydl_opts(settings)
        info = await extract_info_async(target, opts)

        bvid = str(info.get("id") or "").strip() or hashlib.sha1(
            target.encode()
        ).hexdigest()[:12]
        page = page_of(info, target)
        source_key = f"bili:{bvid}_p{page}" if page > 1 else f"bili:{bvid}"

        fields = {
            "source_key": source_key,
            "url": str(info.get("webpage_url") or target),
            "title": (info.get("title") or "").strip() or target[:80],
            "author": (info.get("uploader") or "").strip(),
            "platform": "bilibili",
            "content_type": "video",
            "duration": int(info.get("duration") or 0),
        }

        if preview:
            return ExtractResult(
                **fields,
                coverage="partial",
                description=(info.get("description") or "").strip()[:PREVIEW_CHARS],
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
                warnings=low_info_warnings(cached, fields["duration"]),
            )

        text = ""
        paid_service_used = ""
        if subtitle_url := pick_subtitle_url(info):
            try:
                response = await client.get(subtitle_url, timeout=15)
                response.raise_for_status()
                text = parse_subtitle_text(response.text)
            except httpx.HTTPError:
                text = ""  # 字幕拉不下来就退回音频转录，别让整条链接失败

        if not text:
            with tempfile.TemporaryDirectory(prefix="clip_bili_") as tmp:
                media = await download_media_async(target, opts, Path(tmp))
                text, paid_service_used = await transcribe_media(
                    media, settings, client, free_only=free_only
                )

        if not text.strip():
            raise ClipError(
                E_NO_MEDIA,
                "B站既无字幕也未转出文本",
                "换一条有字幕的分集，或确认 ASR 服务可用后重试",
            )

        write_text_cache(cdir, source_key, text)
        return ExtractResult(
            **fields,
            coverage="audio_only",
            text=text,
            missing_reason=AUDIO_ONLY_NOTE,
            paid_service_used=paid_service_used,
            warnings=low_info_warnings(text, fields["duration"]),
        )
