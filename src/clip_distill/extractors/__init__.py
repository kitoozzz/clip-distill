"""提取器注册表与统一入口：顺序即优先级，WebExtractor 兜底所有 http(s)。"""
from __future__ import annotations

import httpx

from clip_distill.config import Settings, load_settings
from clip_distill.errors import E_UNSUPPORTED_TARGET, ClipError
from clip_distill.models import ExtractResult

from .base import DEFAULT_HEADERS, BaseExtractor
from .bilibili import BilibiliExtractor
from .douyin import DouyinExtractor
from .local import LocalExtractor
from .web import WebExtractor

__all__ = [
    "EXTRACTORS",
    "BaseExtractor",
    "BilibiliExtractor",
    "DouyinExtractor",
    "LocalExtractor",
    "WebExtractor",
    "extract_one",
]

EXTRACTORS: tuple[BaseExtractor, ...] = (
    LocalExtractor(),
    BilibiliExtractor(),
    DouyinExtractor(),
    WebExtractor(),
)


async def extract_one(
    target: str,
    *,
    preview: bool = False,
    free_only: bool = False,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> ExtractResult:
    """按目标类型分发到唯一提取器；先路由再建 client，自己创建的自己关。"""
    resolved = settings or load_settings()
    extractor = next((item for item in EXTRACTORS if item.can_handle(target)), None)
    if extractor is None:
        raise ClipError(
            E_UNSUPPORTED_TARGET,
            f"不支持的目标: {target}",
            "请提供网页/公众号/抖音/B站链接，或本地音视频文件路径",
        )

    owns_client = client is None
    http_client = client or httpx.AsyncClient(
        headers=DEFAULT_HEADERS, follow_redirects=True
    )
    try:
        return await extractor.extract(
            target,
            preview=preview,
            free_only=free_only,
            settings=resolved,
            client=http_client,
        )
    finally:
        if owns_client:
            await http_client.aclose()
