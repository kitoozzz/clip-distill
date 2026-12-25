"""落库自检：零密钥保存 Markdown、覆盖说明、--prompt 文本、思源离线兜底。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest

from clip_distill.errors import E_SIYUAN_OFFLINE, ClipError
from clip_distill.sinks import (
    build_prompt_bundle,
    push_markdown,
    sanitize_title,
    save_raw_markdown,
    split_front_matter,
)

BODY = "第一段原文，讲清楚核心观点。\n\n第二段原文，给出一个可执行的做法。"


def _result(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "title": "示例标题",
        "source_key": "web:abc123",
        "url": "https://example.com/post",
        "author": "作者名",
        "platform": "web",
        "content_type": "article",
        "coverage": "full",
        "text": BODY,
        "description": "",
        "partial": False,
        "missing_reason": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_sanitize_title_strips_tags_and_fullwidth_slashes() -> None:
    cleaned = sanitize_title("#AI 教程/入门 \\ 实战")
    assert "#" not in cleaned
    assert "AI" not in cleaned
    assert "/" not in cleaned
    assert "\\" not in cleaned
    assert "／" in cleaned and "＼" in cleaned


def test_sanitize_title_truncates_on_sentence_boundary() -> None:
    long_title = "这是一句用来测试截断的中文标题。" * 8
    cleaned = sanitize_title(long_title, max_len=50)
    assert len(cleaned) <= 50
    assert cleaned.endswith("。")


def test_sanitize_title_falls_back_when_empty() -> None:
    assert sanitize_title("   ") == "未命名"


def test_save_raw_markdown_writes_frontmatter_and_body(tmp_path: Path) -> None:
    path = save_raw_markdown(_result(), tmp_path)
    assert path.name == "示例标题.md"

    meta, body = split_front_matter(path.read_text(encoding="utf-8"))
    assert meta["title"] == "示例标题"
    assert meta["source_key"] == "web:abc123"
    assert meta["source_url"] == "https://example.com/post"
    assert meta["platform"] == "web"
    assert meta["content_type"] == "article"
    assert meta["coverage"] == "full"
    assert meta["captured_at"]
    assert "第一段原文" in body
    assert "覆盖说明" not in body


def test_save_raw_markdown_adds_coverage_notice(tmp_path: Path) -> None:
    path = save_raw_markdown(
        _result(coverage="audio_only", missing_reason="仅获取字幕/音频，未分析视频画面"),
        tmp_path,
    )
    text = path.read_text(encoding="utf-8")
    assert "覆盖说明" in text
    assert "未分析视频画面" in text


def test_save_raw_markdown_includes_warnings_and_validate_echoes(tmp_path: Path) -> None:
    from clip_distill.models import LOW_INFO_WARNING
    from clip_distill.sinks.markdown import validate_note

    path = save_raw_markdown(
        _result(
            coverage="audio_only",
            missing_reason="仅获取音频，未分析视频画面",
            text="音乐",
            warnings=[LOW_INFO_WARNING, LOW_INFO_WARNING],
        ),
        tmp_path,
    )
    text = path.read_text(encoding="utf-8")
    assert text.count(LOW_INFO_WARNING) == 1
    assert f"> 提醒：{LOW_INFO_WARNING}" in text
    assert LOW_INFO_WARNING in validate_note(text)

    # full 覆盖下单独带 warnings 也能落盘提醒
    full_path = save_raw_markdown(
        _result(
            source_key="web:warn123",
            title="带提醒文章",
            warnings=[LOW_INFO_WARNING],
        ),
        tmp_path,
    )
    full_text = full_path.read_text(encoding="utf-8")
    assert "> [!warning] 内容提醒" in full_text
    assert f"> 提醒：{LOW_INFO_WARNING}" in full_text


def test_save_raw_markdown_does_not_overwrite_other_source(tmp_path: Path) -> None:
    first = save_raw_markdown(_result(), tmp_path)
    second = save_raw_markdown(_result(source_key="web:other999"), tmp_path)

    assert first != second
    assert first.exists() and second.exists()
    assert "web:abc123" in first.read_text(encoding="utf-8")
    assert "web:other999" in second.read_text(encoding="utf-8")


def test_build_prompt_bundle_contains_template_and_source(tmp_path: Path) -> None:
    bundle = build_prompt_bundle(_result(), "article", templates_dir=Path("templates"))

    assert "## 提炼模板" in bundle
    assert "## 原文" in bundle
    assert "web:abc123" in bundle
    assert "第一段原文" in bundle
    assert "https://example.com/post" in bundle
    # 提示词里的 Frontmatter 必填字段必须与 validate_note 口径一致（含 coverage）
    frontmatter_line = next(line for line in bundle.splitlines() if "Frontmatter" in line)
    for field in ("title", "source_key", "source_url", "platform", "coverage"):
        assert field in frontmatter_line


def test_push_markdown_reports_offline_and_keeps_local_file(tmp_path: Path) -> None:
    md_path = save_raw_markdown(_result(), tmp_path)
    settings = SimpleNamespace(
        siyuan_api_url="http://127.0.0.1:6806",
        siyuan_token="token",
        siyuan_notebook_id="notebook",
    )

    client = MagicMock()
    client.__enter__.return_value = client
    client.post.side_effect = httpx.ConnectError("connection refused")

    with (
        patch("clip_distill.sinks.siyuan.httpx.Client", return_value=client),
        pytest.raises(ClipError) as exc,
    ):
        push_markdown(md_path, settings)

    assert exc.value.code == E_SIYUAN_OFFLINE
    assert str(md_path) in exc.value.saved_artifacts
    assert md_path.exists()


def test_push_markdown_skips_existing_source_key(tmp_path: Path) -> None:
    md_path = save_raw_markdown(_result(), tmp_path)
    settings = SimpleNamespace(
        siyuan_api_url="http://127.0.0.1:6806",
        siyuan_token="token",
        siyuan_notebook_id="notebook",
    )

    query_response = MagicMock()
    query_response.raise_for_status = MagicMock()
    query_response.json = MagicMock(return_value={"code": 0, "data": [{"root_id": "doc1"}]})

    client = MagicMock()
    client.__enter__.return_value = client
    client.post.return_value = query_response

    with patch("clip_distill.sinks.siyuan.httpx.Client", return_value=client):
        outcome = push_markdown(md_path, settings)

    assert outcome == "skipped"
