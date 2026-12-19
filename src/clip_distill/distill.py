"""费用预估与单篇提炼。

两条硬约束：
- 费用预估只做本地静态分析，不联网、不花钱；
- 提炼绝不静默截断原文，超长时由调用方显式选择 `save-raw` 或 `chunk`。
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
import yaml

from clip_distill.cache import hash_file_sha256, read_text_cache
from clip_distill.config import Settings, is_local_url, redact_secret
from clip_distill.errors import (
    E_LLM_KEY_MISSING,
    E_PAID_BLOCKED,
    E_PARTIAL_CONTENT,
    ClipError,
)
from clip_distill.extractors.bilibili import BilibiliExtractor
from clip_distill.extractors.douyin import DouyinExtractor
from clip_distill.extractors.local import LocalExtractor
from clip_distill.extractors.web import WebExtractor, is_wechat_url
from clip_distill.sinks.markdown import FALLBACK_TEMPLATE, split_front_matter

DEFAULT_MAX_CHARS = 24000

# 四个费用分桶
CATEGORY_CACHED_FREE = "cached_free"
CATEGORY_FREE_DIRECT = "free_direct"
CATEGORY_MAY_NEED_PAID = "may_need_paid"
CATEGORY_UNKNOWN = "unknown"
CATEGORIES = (
    CATEGORY_CACHED_FREE,
    CATEGORY_FREE_DIRECT,
    CATEGORY_MAY_NEED_PAID,
    CATEGORY_UNKNOWN,
)

PRICING_NOTE = (
    "单价因服务商与音频时长而异，无法提前精确估价；"
    "免费模式（--free）不会产生任何云端费用。"
)

# 超长原文不提炼时原地打的标签
RAW_TAGS = ("待整理", "超长原文")
LLM_TIMEOUT = 120

_LOCAL = LocalExtractor()
_BILIBILI = BilibiliExtractor()
_DOUYIN = DouyinExtractor()
_WEB = WebExtractor()


# ---------------------------------------------------------------- 费用预估


def _cache_root(settings: Settings) -> Path:
    return Path(getattr(settings, "cache_dir", None) or "cache")


def _text_cache_hit(settings: Settings, key: str) -> bool:
    try:
        return read_text_cache(_cache_root(settings), key) is not None
    except (OSError, ValueError):
        return False


def _web_source_key(url: str) -> str:
    """与 `WebExtractor` 完全一致：平台名 + URL 的 SHA-1 前 12 位。"""
    platform = "wechat" if is_wechat_url(url) else "web"
    return f"{platform}:{hashlib.sha1(url.encode()).hexdigest()[:12]}"


def _local_cache_hit(target: str, settings: Settings) -> bool:
    try:
        digest = hash_file_sha256(Path(target).expanduser())
    except OSError:
        return False
    return _text_cache_hit(settings, f"local:{digest[:12]}")


_BILI_BVID_RE = re.compile(r"/(BV[0-9A-Za-z]+)", re.IGNORECASE)
_DOUYIN_ID_RE = re.compile(r"/(?:video|note|slides)/(\d{8,})")
_DETAILS_RE = re.compile(r"(?s)<details>\s*<summary>.*?</summary>\s*(.*?)\s*</details>")


def _bili_cache_hit(url: str, settings: Settings) -> bool:
    match = _BILI_BVID_RE.search(url)
    if not match:
        return False
    bvid = match.group(1)
    page_match = re.search(r"[?&]p=(\d+)", url)
    page = int(page_match.group(1)) if page_match and int(page_match.group(1)) > 1 else 1
    key = f"bili:{bvid}_p{page}" if page > 1 else f"bili:{bvid}"
    return _text_cache_hit(settings, key)


def _douyin_cache_hit(url: str, settings: Settings) -> bool:
    match = _DOUYIN_ID_RE.search(url)
    if not match:
        return False
    return _text_cache_hit(settings, f"douyin:{match.group(1)}")


def _extract_raw_source(raw_body: str) -> str:
    """若文件之前已提炼过，从末尾 `<details>` 取回原文，避免重跑时嵌套折叠块。"""
    matches = _DETAILS_RE.findall(raw_body)
    if matches:
        inner = matches[-1].strip()
        if inner:
            return inner
    return raw_body.strip()


def _ensure_coverage_banner(meta: dict[str, Any], distilled: str) -> str:
    coverage = str(meta.get("coverage") or "").strip()
    if not coverage or coverage == "full":
        return distilled
    if "覆盖说明" in distilled or "覆盖缺口" in distilled:
        return distilled
    banner = (
        f"> [!warning] 覆盖说明\n"
        f"> 本文基于非完整来源（{coverage}）整理，结论请结合原始出处核对。\n\n"
    )
    return banner + distilled


def _local_asr_enabled(settings: Settings) -> bool:
    """ASR 地址指向本机回环地址时，视为无需密钥、不计费的本地免费语音识别。"""
    base = str(getattr(settings, "asr_api_base", "") or "").strip()
    return is_local_url(base)


def _transcribe_reason(settings: Settings) -> str:
    if _local_asr_enabled(settings):
        return "需要本地免费语音识别（在本机运行，不产生云端费用）"
    return "需要云端语音转录（按音频时长计费）"


def _classify(target: str, settings: Settings) -> tuple[str, str]:
    """返回（分桶, 面向人类的理由）。纯本地判断，不访问网络。"""
    text = target.strip()
    if not text:
        return CATEGORY_UNKNOWN, "空目标，无法判断"

    if _DOUYIN.can_handle(text):
        if _douyin_cache_hit(text, settings):
            return CATEGORY_CACHED_FREE, "抖音视频已命中本地缓存，直接复用，不再花钱"
        return (
            CATEGORY_MAY_NEED_PAID,
            f"抖音视频：有现成文案或已缓存则免费，否则{_transcribe_reason(settings)}",
        )
    if _BILIBILI.can_handle(text):
        if _bili_cache_hit(text, settings):
            return CATEGORY_CACHED_FREE, "B站视频已命中本地缓存，直接复用，不再花钱"
        return (
            CATEGORY_MAY_NEED_PAID,
            f"B站视频：有字幕或已缓存则免费，否则{_transcribe_reason(settings)}",
        )
    if _WEB.can_handle(text):
        if _text_cache_hit(settings, _web_source_key(text)):
            return CATEGORY_CACHED_FREE, "已命中本地原文缓存，直接复用，不联网也不花钱"
        label = "公众号" if is_wechat_url(text) else "公开网页"
        return CATEGORY_FREE_DIRECT, f"{label}正文可直接抓取，全程免费"
    if _LOCAL.can_handle(text):
        if _local_cache_hit(text, settings):
            return CATEGORY_CACHED_FREE, "本地音视频已命中转录缓存，不再消耗转录费用"
        return (
            CATEGORY_MAY_NEED_PAID,
            f"本地音视频：{_transcribe_reason(settings)}",
        )
    return CATEGORY_UNKNOWN, "既不是可识别的网页链接，也不是本地音视频文件"


def estimate_targets(targets: list[str], settings: Settings) -> dict[str, Any]:
    """逐条静态分类并汇总，零网络调用、零费用。"""
    items: list[dict[str, str]] = []
    summary = dict.fromkeys(CATEGORIES, 0)

    for target in targets:
        category, reason = _classify(target, settings)
        summary[category] += 1
        items.append({"target": target, "category": category, "reason": reason})

    asr_base = str(getattr(settings, "asr_api_base", "") or "")
    llm_base = str(getattr(settings, "llm_api_base", "") or "")
    asr_ready = bool(getattr(settings, "asr_api_key", "")) or _local_asr_enabled(settings)
    return {
        "ok": True,
        "total": len(targets),
        "summary": summary,
        "pricing_note": PRICING_NOTE,
        "data_destination": {
            "asr": asr_base if asr_ready else "未启用",
            "llm": llm_base if getattr(settings, "llm_api_key", "") else "未启用",
        },
        "items": items,
    }


# ---------------------------------------------------------------- 文件读写


def _render_document(meta: dict[str, Any], body: str) -> str:
    body = body.strip() + "\n"
    if not meta:
        return body
    front_matter = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
    return f"---\n{front_matter}---\n\n{body}"


def _ensure_tags(meta: dict[str, Any], required: tuple[str, ...]) -> dict[str, Any]:
    """把必需标签补进 frontmatter，已有的顺序和值都保留。"""
    raw = meta.get("tags")
    if isinstance(raw, str):
        tags = [raw]
    elif isinstance(raw, list):
        tags = [str(item) for item in raw]
    else:
        tags = []
    for tag in required:
        if tag not in tags:
            tags.append(tag)
    meta["tags"] = tags
    return meta


def _details_block(body: str) -> str:
    return f"<details>\n<summary>原始原文</summary>\n\n{body.strip()}\n\n</details>"


# ---------------------------------------------------------------- 分段


def split_into_chunks(body: str, max_chars: int) -> list[str]:
    """按自然段聚合成每段不超过 `max_chars` 的片段，一字不丢。"""
    limit = max(1, int(max_chars))
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]

    pieces: list[str] = []
    for paragraph in paragraphs:
        while len(paragraph) > limit:
            pieces.append(paragraph[:limit])
            paragraph = paragraph[limit:]
        if paragraph:
            pieces.append(paragraph)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if not current:
            current = piece
        elif len(current) + len(piece) + 2 <= limit:
            current = f"{current}\n\n{piece}"
        else:
            chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


# ---------------------------------------------------------------- LLM 调用


def _templates_dir() -> Path:
    """源码布局是 `src/clip_distill/distill.py`，模板在项目根 `templates/`。"""
    root = Path(__file__).resolve().parents[2]
    candidate = root / "templates"
    return candidate if candidate.is_dir() else root / "src" / "templates"


def _build_prompt(body: str, template_name: str, note: str = "") -> str:
    template_path = _templates_dir() / f"{template_name}.md"
    template = (
        template_path.read_text(encoding="utf-8").strip()
        if template_path.is_file()
        else FALLBACK_TEMPLATE
    )
    lines = [
        "你是一位严谨的知识提炼助手。请只基于下方【原文】整理笔记，",
        "不要补充原文没有的事实；信息不足处写明「原文未提及」。",
        "",
        "## 提炼模板",
        template,
        "",
        "## 输出要求",
        "1. 直接输出 Markdown 笔记正文，不要输出 YAML Frontmatter。",
        "2. 保留专有名词、数字与限定词，不改编观点。",
    ]
    if note:
        lines.extend(["", "## 本次范围", note])
    lines.extend(["", "## 原文", body])
    return "\n".join(lines)


async def _call_llm(
    prompt: str, settings: Settings, client: httpx.AsyncClient
) -> str:
    base = str(getattr(settings, "llm_api_base", "") or "").rstrip("/")
    api_key = str(getattr(settings, "llm_api_key", "") or "")
    model = str(getattr(settings, "llm_model", "") or "")

    response = await client.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        },
        timeout=LLM_TIMEOUT,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]

    # 模型偶尔无视要求自行加 Frontmatter，这里剥掉但保留其后的正文。
    _, stripped = split_front_matter(str(content or ""))
    distilled = stripped.strip()
    if not distilled:
        raise ValueError("大模型返回了空内容")
    return distilled


async def _distill_chunked(
    chunks: list[str],
    settings: Settings,
    client: httpx.AsyncClient,
    template_name: str,
) -> str:
    parts: list[str] = []
    for index, chunk in enumerate(chunks, 1):
        note = (
            f"这是原文的第 {index}/{len(chunks)} 段，只提炼本段要点；"
            "不要总结未出现的其他段落，也不要省略本段的关键细节。"
        )
        parts.append(
            await _call_llm(_build_prompt(chunk, template_name, note), settings, client)
        )
    return "\n\n".join(part for part in parts if part).strip()


# ---------------------------------------------------------------- 单篇提炼


async def distill_markdown(
    md_path: Path,
    settings: Settings,
    *,
    template_name: str = "article",
    on_overflow: Literal["error", "save-raw", "chunk"] = "error",
    free_only: bool = False,
    max_chars: int = DEFAULT_MAX_CHARS,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """对已落盘的原文 Markdown 单独提炼，不重新抓取、不重新转录。"""
    path = Path(md_path).expanduser()
    text = path.read_text(encoding="utf-8")
    meta, raw_body = split_front_matter(text)
    source_body = _extract_raw_source(raw_body)
    body = source_body.strip()

    if free_only:
        raise ClipError(
            E_PAID_BLOCKED,
            "当前为免费模式，已阻止调用云端 LLM 提炼",
            "去掉 --free 或改用 fetch --prompt 手动粘贴给网页版 AI",
            saved_artifacts=[str(path)],
        )

    too_long = len(body) > max_chars
    if too_long and on_overflow == "error":
        raise ClipError(
            E_PARTIAL_CONTENT,
            f"原文共 {len(body)} 字，超过单次提炼上限（{max_chars} 字），"
            "已停止以避免悄悄截断",
            "可改用 --overflow save-raw 保留原文，或用 --overflow chunk 分段提炼",
            saved_artifacts=[str(path)],
        )

    if too_long and on_overflow == "save-raw":
        _ensure_tags(meta, RAW_TAGS)
        path.write_text(_render_document(meta, raw_body), encoding="utf-8")
        return {
            "ok": True,
            "mode": "save-raw",
            "saved_path": str(path),
            "paid_service_used": "",
        }

    api_key = str(getattr(settings, "llm_api_key", "") or "").strip()
    if not api_key:
        raise ClipError(
            E_LLM_KEY_MISSING,
            "未配置 LLM_API_KEY，无法调用云端大模型提炼",
            "在 .env 中填入 LLM_API_KEY，或改用 fetch --prompt 手动粘贴给网页版 AI",
            saved_artifacts=[str(path)],
        )

    owns_client = client is None
    # 本机 Ollama / LM Studio 等回环地址跳过系统代理，避免开梯子时连不上。
    llm_base = str(getattr(settings, "llm_api_base", "") or "")
    http_client = client or httpx.AsyncClient(
        follow_redirects=True, trust_env=not is_local_url(llm_base)
    )
    try:
        if too_long and on_overflow == "chunk":
            distilled = await _distill_chunked(
                split_into_chunks(body, max_chars),
                settings,
                http_client,
                template_name,
            )
        else:
            distilled = await _call_llm(
                _build_prompt(body, template_name), settings, http_client
            )
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as err:
        # 网络、HTTP、空响应、返回结构异常一律降级，绝不动原文件。
        return {
            "ok": False,
            "fallback": True,
            "saved_path": str(path),
            "error": redact_secret(str(err)),
        }
    finally:
        if owns_client:
            await http_client.aclose()

    final_distilled = _ensure_coverage_banner(meta, distilled)
    path.write_text(
        _render_document(meta, f"{final_distilled}\n\n{_details_block(source_body)}"),
        encoding="utf-8",
    )
    host = urlsplit(str(getattr(settings, "llm_api_base", "") or "")).hostname
    return {
        "ok": True,
        "mode": "distilled",
        "saved_path": str(path),
        "paid_service_used": f"llm:{host or getattr(settings, 'llm_api_base', '')}",
    }
