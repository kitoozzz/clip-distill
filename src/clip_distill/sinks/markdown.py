"""Markdown 落地：零 AI 密钥保存干净原文，或拼一段可直接粘贴给网页版 AI 的提炼指令。"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from clip_distill.models import LOW_INFO_WARNING, ExtractResult

DEFAULT_TITLE = "未命名"
DEFAULT_TEMPLATE_NAME = "article"

# validate_note 的核对口径：必填来源字段、覆盖说明关键词、正文占位文字
REQUIRED_NOTE_FIELDS = ("title", "source_key", "source_url", "platform", "coverage")
COVERAGE_NOTICE_KEYWORDS = ("覆盖说明", "覆盖缺口")
EMPTY_BODY_MARKER = "（原文为空）"

# 文件名只转全角，不删字符：既能跨平台落盘，也不丢标题信息。
_FILENAME_TRANSLATION = str.maketrans(
    {
        "/": "／",
        "\\": "＼",
        ":": "：",
        "*": "＊",
        "?": "？",
        '"': "＂",
        "<": "＜",
        ">": "＞",
        "|": "｜",
    }
)
# `#标签` 指前面是空白或行首的 hashtag，避免误伤 `C#`。
_TAG_RE = re.compile(r"(?<!\S)#[^\s#]+")
_BREAK_CHARS = "。！？；…!?;.，,、：: "
_TRAILING_JUNK = " .、，,;；:：-—_／＼"

FALLBACK_TEMPLATE = (
    "请按「一句话主旨 / 核心知识主线 / 关键概念与金句 / 可迁移启发」四段组织笔记。"
)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sanitize_title(title: str, max_len: int = 50) -> str:
    """去掉 `#标签`、转全角斜杠、按断句截断，得到能安全当文件名和思源标题的串。"""
    text = _TAG_RE.sub(" ", title or "")
    text = re.sub(r"\s+", " ", text).strip().translate(_FILENAME_TRANSLATION)
    if len(text) > max_len:
        head = text[:max_len]
        cut = max((head.rfind(char) for char in _BREAK_CHARS), default=-1)
        text = head[: cut + 1] if cut >= max_len // 3 else head
    return text.strip(_TRAILING_JUNK) or DEFAULT_TITLE


def split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """拆出 YAML Frontmatter 与正文；没有或解析失败时原样当正文。"""
    match = re.match(r"(?s)\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", text)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError:
        return {}, text
    return (meta if isinstance(meta, dict) else {}), match.group(2)


def validate_note(md_text: str) -> list[str]:
    """轻量核对一篇笔记：来源字段齐全、覆盖缺口有交代、正文不是占位文字。

    返回警告列表，空列表表示没发现问题；只做静态检查，不联网、不调模型。
    """
    warnings: list[str] = []
    meta, body = split_front_matter(md_text or "")
    if not meta:
        warnings.append("未找到 YAML Frontmatter，来源信息无法核对")
    for field in REQUIRED_NOTE_FIELDS:
        if not str(meta.get(field) or "").strip():
            warnings.append(f"缺少必填字段：{field}")

    coverage = str(meta.get("coverage") or "").strip()
    if (
        coverage
        and coverage != "full"
        and not any(word in body for word in COVERAGE_NOTICE_KEYWORDS)
    ):
        warnings.append(
            f"coverage 为 {coverage}，正文缺少覆盖说明"
            "（需写明「覆盖说明」或「覆盖缺口」）"
        )

    stripped = body.strip()
    if not stripped or stripped == EMPTY_BODY_MARKER:
        warnings.append("正文为空或只有占位文字，这篇笔记没有可用内容")
    if LOW_INFO_WARNING in body:
        warnings.append(LOW_INFO_WARNING)
    return warnings


def _result_warnings(result: ExtractResult) -> list[str]:
    raw = getattr(result, "warnings", None) or []
    seen: list[str] = []
    for item in raw:
        text = str(item).strip()
        if text and text not in seen:
            seen.append(text)
    return seen


def _coverage_notice(result: ExtractResult) -> str:
    coverage = str(getattr(result, "coverage", "full") or "full")
    partial = bool(getattr(result, "partial", False))
    warnings = _result_warnings(result)
    if coverage == "full" and not partial and not warnings:
        return ""

    if coverage != "full" or partial:
        reason = str(getattr(result, "missing_reason", "") or "").strip()
        lines = ["> [!warning] 覆盖说明", f"> 本文不是完整覆盖：{reason or '内容可能缺失'}"]
        if coverage == "audio_only":
            lines.append(
                "> 仅基于字幕或语音转录整理，未分析视频画面（图表、演示、字幕特效等可能缺失）。"
            )
    else:
        lines = ["> [!warning] 内容提醒"]
    for warning in warnings:
        lines.append(f"> 提醒：{warning}")
    return "\n".join(lines) + "\n\n"


def _existing_source_key(path: Path) -> str | None:
    try:
        meta, _ = split_front_matter(path.read_text(encoding="utf-8"))
    except OSError:
        return None
    return str(meta.get("source_key") or "").strip() or None


def save_raw_markdown(result: ExtractResult, output_dir: Path) -> Path:
    """零密钥直接落盘：Frontmatter + 覆盖说明 + 干净原文，不调用任何模型。"""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    title = sanitize_title(str(getattr(result, "title", "") or result.source_key))
    path = output_dir / f"{title}.md"
    if _existing_source_key(path) not in (None, str(result.source_key)):
        # 同名不同源不能互相覆盖，加一段 source_key 尾巴区分。
        suffix = re.sub(r"[^A-Za-z0-9]+", "", str(result.source_key))[-8:]
        path = output_dir / f"{title}_{suffix or 'dup'}.md"

    meta = {
        "title": title,
        "source_key": str(result.source_key),
        "source_url": str(getattr(result, "url", "") or ""),
        "author": str(getattr(result, "author", "") or ""),
        "platform": str(getattr(result, "platform", "") or ""),
        "content_type": str(getattr(result, "content_type", "") or "article"),
        "coverage": str(getattr(result, "coverage", "") or "full"),
        "captured_at": _now_iso(),
    }
    front_matter = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
    body = (
        str(getattr(result, "text", "") or "")
        or str(getattr(result, "description", "") or "")
    ).strip() or EMPTY_BODY_MARKER

    path.write_text(
        f"---\n{front_matter}---\n\n{_coverage_notice(result)}{body}\n",
        encoding="utf-8",
    )
    return path


def _default_templates_dir() -> Path:
    """源码布局是 `src/clip_distill/sinks/markdown.py`，模板在项目根 `templates/`。"""
    root = Path(__file__).resolve().parents[3]
    candidate = root / "templates"
    return candidate if candidate.is_dir() else root / "src" / "templates"


def build_prompt_bundle(
    result: ExtractResult,
    template_name: str = DEFAULT_TEMPLATE_NAME,
    templates_dir: Path | None = None,
) -> str:
    """拼出可直接粘贴给网页版 ChatGPT / Claude 的完整提炼指令 + 原文。"""
    directory = Path(templates_dir) if templates_dir else _default_templates_dir()
    template_path = directory / f"{template_name}.md"
    template = (
        template_path.read_text(encoding="utf-8").strip()
        if template_path.is_file()
        else FALLBACK_TEMPLATE
    )

    text = (
        str(getattr(result, "text", "") or "")
        or str(getattr(result, "description", "") or "")
    ).strip()
    notice = _coverage_notice(result)
    coverage = str(getattr(result, "coverage", "") or "full")

    lines = [
        "你是一位严谨的知识提炼助手。请只基于下方【原文】整理笔记，",
        "不要补充原文没有的事实；信息不足处写明「原文未提及」。",
        "",
        "## 提炼模板",
        template,
        "",
        "## 输出要求",
        (
            "1. 直接输出 Markdown 笔记正文，顶部带 YAML Frontmatter："
            "title / source_key / source_url / author / platform / coverage / "
            "tags / captured_at（coverage 必填，与 validate_note 校验口径一致）。"
        ),
        f"2. source_key 必须原样使用：`{result.source_key}`。",
        "3. 保留专有名词、数字与限定词，不改编观点。",
        (
            "4. 末尾用 `<details><summary>原始转录</summary>` 折叠原文；"
            "折叠前只修正识别错字并按语义分段，不改原意。"
        ),
        "",
        "## 来源信息",
        f"- 标题：{getattr(result, 'title', '') or '（未知）'}",
        f"- 作者：{getattr(result, 'author', '') or '（未知）'}",
        f"- 平台：{getattr(result, 'platform', '') or '（未知）'}",
        f"- 链接：{getattr(result, 'url', '') or '（无）'}",
        f"- 内容类型：{getattr(result, 'content_type', '') or 'article'}",
        f"- 覆盖范围：{coverage}",
    ]
    if notice:
        lines.extend(["", notice.rstrip()])
    lines.extend(["", "## 原文", text or EMPTY_BODY_MARKER, ""])
    return "\n".join(lines)
