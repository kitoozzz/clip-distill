"""本地音视频提取：按文件内容 SHA-256 认人，改名、换目录都不重复花钱。"""
from __future__ import annotations

from pathlib import Path

import httpx

from clip_distill.cache import hash_file_sha256, read_text_cache, write_text_cache
from clip_distill.config import Settings
from clip_distill.models import ExtractResult

from .base import cache_dir, low_info_warnings, transcribe_media_with_meta

AUDIO_SUFFIXES = frozenset({".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus"})
VIDEO_SUFFIXES = frozenset(
    {".mp4", ".mov", ".mkv", ".webm", ".flv", ".avi", ".m4v", ".ts"}
)
MEDIA_SUFFIXES = AUDIO_SUFFIXES | VIDEO_SUFFIXES


class LocalExtractor:
    name = "local"

    def can_handle(self, target: str) -> bool:
        if target.startswith(("http://", "https://")):
            return False
        path = Path(target).expanduser()
        return path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES

    async def extract(
        self,
        target: str,
        *,
        preview: bool,
        free_only: bool,
        settings: Settings,
        client: httpx.AsyncClient,
    ) -> ExtractResult:
        path = Path(target).expanduser().resolve()
        digest = hash_file_sha256(path)
        source_key = f"local:{digest[:12]}"
        size_kb = path.stat().st_size // 1024

        fields = {
            "source_key": source_key,
            "url": path.as_uri(),
            "title": path.stem,
            "author": "",
            "platform": "local",
            "content_type": "audio" if path.suffix.lower() in AUDIO_SUFFIXES else "video",
        }

        if preview:
            return ExtractResult(
                **fields,
                coverage="partial",
                description=f"本地文件（{size_kb} KB）: {path.name}",
                partial=True,
                missing_reason="预览模式仅获取文件信息",
            )

        cdir = cache_dir(settings)
        if cached := read_text_cache(cdir, source_key):
            return ExtractResult(
                **fields,
                coverage="audio_only",
                text=cached,
                cached=True,
                missing_reason="仅语音转录，未分析画面",
                warnings=low_info_warnings(cached),
            )

        text, paid_service_used = await transcribe_media_with_meta(
            path, settings, client, free_only=free_only
        )
        write_text_cache(cdir, source_key, text)
        return ExtractResult(
            **fields,
            coverage="audio_only",
            text=text,
            missing_reason="仅语音转录，未分析画面",
            paid_service_used=paid_service_used,
            warnings=low_info_warnings(text),
        )
