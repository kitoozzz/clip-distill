"""单篇提炼自检：费用预估四分类、免费闸、超长三种策略、失败不毁原文。"""
from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from clip_distill.cache import write_text_cache
from clip_distill.config import Settings
from clip_distill.distill import (
    DEFAULT_MAX_CHARS,
    distill_markdown,
    estimate_targets,
    split_into_chunks,
)
from clip_distill.errors import (
    E_LLM_KEY_MISSING,
    E_PAID_BLOCKED,
    E_PARTIAL_CONTENT,
    ClipError,
)
from clip_distill.sinks.markdown import split_front_matter

BODY = "第一段原文，讲清楚核心观点。\n\n第二段原文，给出一个可执行的做法。"


class FakeResponse:
    """够用的 httpx.Response 替身：只有 raise_for_status 和 json。"""

    def __init__(self, content: str) -> None:
        self._content = content

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return {"choices": [{"message": {"content": self._content}}]}


class FakeClient:
    """记录每次调用，按顺序吐出预设内容；不发任何真实网络请求。"""

    def __init__(
        self, contents: list[str] | None = None, error: Exception | None = None
    ) -> None:
        self.calls: list[dict[str, Any]] = []
        self._contents = list(contents or [])
        self._error = error

    async def post(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if self._error is not None:
            raise self._error
        content = self._contents.pop(0) if self._contents else "默认提炼结果"
        return FakeResponse(content)

    async def aclose(self) -> None:
        return None


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_api_key": "sk-test",
        "llm_api_base": "https://api.deepseek.com/v1",
        "llm_model": "deepseek-chat",
        "asr_api_key": "",
        "asr_api_base": "https://api.siliconflow.cn/v1",
        "cache_dir": Path("cache"),
    }
    values.update(overrides)
    return Settings(**values)


def _write_md(path: Path, body: str, **meta: Any) -> Path:
    fields: dict[str, Any] = {
        "title": "示例标题",
        "source_key": "web:abc123",
        "source_url": "https://example.com/post",
    }
    fields.update(meta)
    front_matter = yaml.safe_dump(fields, allow_unicode=True, sort_keys=False)
    path.write_text(f"---\n{front_matter}---\n\n{body}\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------- 费用预估


def test_estimate_targets_counts_four_buckets(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    cached_url = "https://example.com/cached"
    key = f"web:{hashlib.sha1(cached_url.encode()).hexdigest()[:12]}"
    write_text_cache(cache_dir, key, "缓存里的原文")

    audio = tmp_path / "talk.mp3"
    audio.write_bytes(b"fake-audio")

    targets = [
        cached_url,
        "https://example.com/fresh",
        "https://www.bilibili.com/video/BV1xx411c7mD",
        str(audio),
        "随手一段文字，不是链接",
    ]
    report = estimate_targets(targets, _settings(cache_dir=cache_dir))

    assert report["ok"] is True
    assert report["total"] == 5
    assert report["summary"] == {
        "cached_free": 1,
        "free_direct": 1,
        "may_need_paid": 2,
        "unknown": 1,
    }
    assert len(report["items"]) == 5
    categories = {item["target"]: item["category"] for item in report["items"]}
    assert categories[cached_url] == "cached_free"
    assert categories["https://example.com/fresh"] == "free_direct"
    assert categories[str(audio)] == "may_need_paid"
    assert all(item["reason"] for item in report["items"])


def test_estimate_targets_reports_data_destination(tmp_path: Path) -> None:
    no_key = estimate_targets(["https://example.com/a"], _settings(llm_api_key=""))
    assert no_key["data_destination"] == {"asr": "未启用", "llm": "未启用"}
    assert "--free" in no_key["pricing_note"]

    with_key = estimate_targets(
        ["https://example.com/a"],
        _settings(llm_api_key="sk-test", asr_api_key="sk-asr"),
    )
    assert with_key["data_destination"]["llm"] == "https://api.deepseek.com/v1"
    assert with_key["data_destination"]["asr"] == "https://api.siliconflow.cn/v1"


def test_estimate_targets_distinguishes_local_free_asr(tmp_path: Path) -> None:
    audio = tmp_path / "podcast.m4a"
    audio.write_bytes(b"fake-audio")
    settings = _settings(
        cache_dir=tmp_path / "cache",
        asr_api_base="http://127.0.0.1:9000/v1",
        asr_api_key="",
    )

    report = estimate_targets(
        [str(audio), "https://www.bilibili.com/video/BV1xx411c7mD"], settings
    )

    for item in report["items"]:
        assert "本地免费语音识别" in item["reason"]
        assert "按音频时长计费" not in item["reason"]
    assert report["data_destination"]["asr"] == "http://127.0.0.1:9000/v1"

    cloud = estimate_targets(
        [str(audio)],
        _settings(cache_dir=tmp_path / "cache", asr_api_key="sk-asr"),
    )
    assert "云端语音转录" in cloud["items"][0]["reason"]


def test_estimate_targets_local_hit_uses_audio_cache(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    audio = tmp_path / "podcast.m4a"
    audio.write_bytes(b"fake-audio")

    digest = hashlib.sha256(audio.read_bytes()).hexdigest()
    write_text_cache(cache_dir, f"local:{digest[:12]}", "已转录好的文字")

    report = estimate_targets([str(audio)], _settings(cache_dir=cache_dir))

    assert report["summary"]["cached_free"] == 1
    assert report["summary"]["may_need_paid"] == 0


def test_estimate_targets_does_not_touch_network(monkeypatch: pytest.MonkeyPatch) -> None:
    # 预估阶段任何联网尝试都应被显式判为失败，这里用会爆炸的替身兜底。
    def boom(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("费用预估不允许联网")

    monkeypatch.setattr(httpx.AsyncClient, "get", boom)
    monkeypatch.setattr(httpx.AsyncClient, "post", boom)

    report = estimate_targets(["https://example.com/x"], _settings())
    assert report["summary"]["free_direct"] == 1


# ---------------------------------------------------------------- 免费硬闸


def test_free_mode_blocks_llm_and_keeps_file(tmp_path: Path) -> None:
    md_path = _write_md(tmp_path / "note.md", BODY)
    before = md_path.read_text(encoding="utf-8")
    client = FakeClient(["不该被调用"])

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            distill_markdown(md_path, _settings(), free_only=True, client=client)
        )

    assert exc.value.code == E_PAID_BLOCKED
    assert str(md_path) in exc.value.saved_artifacts
    assert "免费模式" in exc.value.message
    assert client.calls == []
    assert md_path.read_text(encoding="utf-8") == before


# ---------------------------------------------------------------- 超长原文


def test_overflow_error_stops_instead_of_truncating(tmp_path: Path) -> None:
    md_path = _write_md(tmp_path / "long.md", BODY)
    before = md_path.read_text(encoding="utf-8")
    client = FakeClient()

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            distill_markdown(md_path, _settings(), max_chars=10, client=client)
        )

    assert exc.value.code == E_PARTIAL_CONTENT
    assert "超过单次提炼上限" in exc.value.message
    assert str(md_path) in exc.value.saved_artifacts
    assert client.calls == []
    assert md_path.read_text(encoding="utf-8") == before


def test_overflow_save_raw_marks_tags_without_calling_llm(tmp_path: Path) -> None:
    md_path = _write_md(tmp_path / "long.md", BODY, tags=["已有标签"])
    client = FakeClient()

    outcome = asyncio.run(
        distill_markdown(
            md_path,
            _settings(),
            on_overflow="save-raw",
            max_chars=10,
            client=client,
        )
    )

    assert outcome == {
        "ok": True,
        "mode": "save-raw",
        "saved_path": str(md_path),
        "paid_service_used": "",
    }
    assert client.calls == []

    meta, body = split_front_matter(md_path.read_text(encoding="utf-8"))
    assert meta["tags"] == ["已有标签", "待整理", "超长原文"]
    assert meta["title"] == "示例标题"
    assert body.strip() == BODY


def test_overflow_chunk_distills_each_part_and_keeps_original(
    tmp_path: Path,
) -> None:
    body = "\n\n".join(f"第{index}段原文内容，保留所有细节。" for index in range(1, 5))
    md_path = _write_md(tmp_path / "long.md", body)
    client = FakeClient(["分段一提炼", "分段二提炼", "分段三提炼", "分段四提炼"])

    outcome = asyncio.run(
        distill_markdown(
            md_path, _settings(), on_overflow="chunk", max_chars=30, client=client
        )
    )

    assert outcome["ok"] is True
    assert outcome["mode"] == "distilled"
    assert len(client.calls) > 1

    text = md_path.read_text(encoding="utf-8")
    meta, rendered = split_front_matter(text)
    assert meta["title"] == "示例标题"
    assert "分段一提炼" in rendered
    assert "<details>" in rendered and "<summary>原始原文</summary>" in rendered
    assert body in rendered


def test_split_into_chunks_never_loses_text() -> None:
    body = "\n\n".join(["短段落。", "超长段落内容。" * 30, "结尾段落。"])
    chunks = split_into_chunks(body, 80)

    assert chunks
    assert all(len(chunk) <= 80 for chunk in chunks)
    assert "".join(chunks).replace("\n", "") == body.replace("\n", "")


# ---------------------------------------------------------------- 失败降级


def test_llm_failure_keeps_original_file_intact(tmp_path: Path) -> None:
    md_path = _write_md(tmp_path / "note.md", BODY)
    before = md_path.read_bytes()
    client = FakeClient(error=httpx.ConnectError("connection refused sk-abcdef123456"))

    outcome = asyncio.run(distill_markdown(md_path, _settings(), client=client))

    assert outcome["ok"] is False
    assert outcome["fallback"] is True
    assert outcome["saved_path"] == str(md_path)
    assert "sk-abcdef123456" not in outcome["error"]
    assert md_path.read_bytes() == before


def test_empty_llm_response_falls_back(tmp_path: Path) -> None:
    md_path = _write_md(tmp_path / "note.md", BODY)
    before = md_path.read_text(encoding="utf-8")
    client = FakeClient([""])

    outcome = asyncio.run(distill_markdown(md_path, _settings(), client=client))

    assert outcome["ok"] is False
    assert "空内容" in outcome["error"]
    assert md_path.read_text(encoding="utf-8") == before


def test_missing_llm_key_raises_with_saved_artifact(tmp_path: Path) -> None:
    md_path = _write_md(tmp_path / "note.md", BODY)
    client = FakeClient()

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            distill_markdown(md_path, _settings(llm_api_key=""), client=client)
        )

    assert exc.value.code == E_LLM_KEY_MISSING
    assert str(md_path) in exc.value.saved_artifacts
    assert client.calls == []


# ---------------------------------------------------------------- 成功回填


def test_distill_success_writes_back_and_reports_paid_service(
    tmp_path: Path,
) -> None:
    md_path = _write_md(tmp_path / "note.md", BODY, tags=["已有标签"])
    client = FakeClient(["## 一句话主旨\n\n提炼后的正文。"])

    outcome = asyncio.run(distill_markdown(md_path, _settings(), client=client))

    assert outcome["ok"] is True
    assert outcome["mode"] == "distilled"
    assert outcome["saved_path"] == str(md_path)
    assert outcome["paid_service_used"] == "llm:api.deepseek.com"

    assert len(client.calls) == 1
    assert client.calls[0]["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert client.calls[0]["headers"]["Authorization"] == "Bearer sk-test"

    meta, rendered = split_front_matter(md_path.read_text(encoding="utf-8"))
    assert meta["title"] == "示例标题"
    assert meta["source_key"] == "web:abc123"
    assert meta["tags"] == ["已有标签"]
    assert "提炼后的正文" in rendered
    assert "<summary>原始原文</summary>" in rendered
    assert BODY in rendered


def test_distill_prompt_contains_template_and_original(tmp_path: Path) -> None:
    md_path = _write_md(tmp_path / "note.md", BODY)
    client = FakeClient(["提炼结果"])

    asyncio.run(
        distill_markdown(md_path, _settings(), template_name="article", client=client)
    )

    prompt = client.calls[0]["json"]["messages"][0]["content"]
    assert "## 提炼模板" in prompt
    assert "## 原文" in prompt
    assert "第一段原文" in prompt
    assert "不要补充原文没有的事实" in prompt


def test_local_llm_client_bypasses_system_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    md_path = _write_md(tmp_path / "note.md", BODY)
    created: dict[str, Any] = {}

    class _Client(FakeClient):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(["本地模型提炼结果"])
            created.update(kwargs)

    monkeypatch.setattr("clip_distill.distill.httpx.AsyncClient", _Client)

    outcome = asyncio.run(
        distill_markdown(
            md_path,
            _settings(llm_api_base="http://127.0.0.1:11434/v1"),
            client=None,
        )
    )

    assert outcome["ok"] is True
    assert created["trust_env"] is False
    assert created["follow_redirects"] is True


def test_remote_llm_client_keeps_proxy_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    md_path = _write_md(tmp_path / "note.md", BODY)
    created: dict[str, Any] = {}

    class _Client(FakeClient):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(["远端模型提炼结果"])
            created.update(kwargs)

    monkeypatch.setattr("clip_distill.distill.httpx.AsyncClient", _Client)

    outcome = asyncio.run(distill_markdown(md_path, _settings(), client=None))

    assert outcome["ok"] is True
    assert created["trust_env"] is True


def test_default_max_chars_contract() -> None:
    assert DEFAULT_MAX_CHARS == 24000
    # 短正文在默认上限下不会被当成超长
    assert len(BODY) < DEFAULT_MAX_CHARS
