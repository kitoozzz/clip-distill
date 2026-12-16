"""M2 落库与 CLI 自检：笔记校验、思源会话幂等、estimate 与 distill 子命令。"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self
from unittest.mock import MagicMock, patch

import pytest

from clip_distill import cli
from clip_distill.errors import E_PAID_BLOCKED
from clip_distill.sinks.markdown import validate_note
from clip_distill.sinks.siyuan import push_markdown, reset_session_cache

BODY = "第一段原文，讲清楚核心观点。\n\n第二段原文，给出一个可执行的做法。"


def _md_text(body: str = BODY, **meta_overrides: Any) -> str:
    """拼一篇带 YAML Frontmatter 的笔记；把某字段传 None 模拟缺字段。"""
    meta: dict[str, Any] = {
        "title": "示例笔记",
        "source_key": "web:abc123",
        "source_url": "https://example.com/post",
        "platform": "web",
        "coverage": "full",
    }
    meta.update(meta_overrides)
    lines = "\n".join(f"{key}: {value}" for key, value in meta.items() if value is not None)
    return f"---\n{lines}\n---\n\n{body}\n"


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        siyuan_api_url="http://127.0.0.1:6806",
        siyuan_token="token",
        siyuan_notebook_id="notebook",
    )


def _fake_client(calls: list[str], replies: dict[str, Any]) -> type:
    """记录每次请求路径的假 httpx.Client，接口路径按需返回固定响应。"""

    class _Client:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *exc: object) -> bool:
            return False

        def post(self, url: str, json: Any = None, headers: Any = None) -> MagicMock:
            path = "/api/" + url.split("/api/", 1)[1]
            calls.append(path)
            response = MagicMock()
            response.raise_for_status = MagicMock()
            response.json = MagicMock(return_value=replies[path])
            return response

    return _Client


@pytest.fixture(autouse=True)
def clean_session_cache() -> Iterator[None]:
    reset_session_cache()
    yield
    reset_session_cache()


@pytest.fixture(autouse=True)
def minimal_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """模拟干净环境：没有密钥、没有思源配置，输出目录落在临时目录。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "clip_distill.config.default_user_env_path",
        lambda: tmp_path / "nonexistent.env",
    )
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "notes"))
    for key in (
        "ASR_API_KEY",
        "LLM_API_KEY",
        "SIYUAN_TOKEN",
        "SIYUAN_NOTEBOOK_ID",
        "SIYUAN_API_URL",
    ):
        monkeypatch.setenv(key, "")
    return tmp_path


# ---------- markdown.validate_note ----------


def test_validate_note_full_coverage_passes() -> None:
    assert validate_note(_md_text()) == []


def test_validate_note_warns_missing_required_fields() -> None:
    warnings = validate_note(_md_text(source_key=None, platform=None, coverage=None))
    joined = " | ".join(warnings)

    for field in ("source_key", "platform", "coverage"):
        assert field in joined, f"缺 {field} 应告警：{warnings}"
    assert "title" not in joined
    assert "source_url" not in joined


def test_validate_note_audio_only_needs_coverage_notice() -> None:
    warnings = validate_note(_md_text(coverage="audio_only"))
    assert any("覆盖说明" in warning for warning in warnings), warnings

    covered = _md_text(
        body="> [!warning] 覆盖说明\n> 仅字幕，未分析视频画面\n\n" + BODY,
        coverage="audio_only",
    )
    assert validate_note(covered) == []


# ---------- siyuan 会话幂等 ----------


def test_siyuan_session_cache_skips_second_push(tmp_path: Path) -> None:
    md_path = tmp_path / "note.md"
    md_path.write_text(_md_text(), encoding="utf-8")
    calls: list[str] = []
    replies = {
        "/api/query/sql": {"code": 0, "data": []},
        "/api/filetree/createDocWithMd": {"code": 0, "data": "doc-1"},
        "/api/attr/setBlockAttrs": {"code": 0, "data": None},
    }

    with patch("clip_distill.sinks.siyuan.httpx.Client", _fake_client(calls, replies)):
        assert push_markdown(md_path, _settings()) == "doc-1"
        first_round = list(calls)
        # 思源 SQL 索引有几秒延迟，同一次批处理里第二次必须靠进程内缓存直接跳过
        assert push_markdown(md_path, _settings()) == "skipped"

    assert len(first_round) == 3
    assert calls == first_round, "会话缓存命中后不应再发任何 HTTP 请求"


# ---------- cli estimate ----------


def _fake_estimate_payload() -> dict[str, Any]:
    return {
        "ok": True,
        "total": 5,
        "summary": {
            "cached_free": 1,
            "free_direct": 2,
            "may_need_paid": 1,
            "unknown": 1,
        },
        "pricing_note": "1 条需转录，按 0.0036 元/分钟估约 0.12 元",
        "data_destination": {"asr": "未启用", "llm": "https://api.deepseek.com/v1"},
        "items": [{"target": "https://example.com/a", "category": "free_direct"}],
    }


def test_cli_estimate_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = _fake_estimate_payload()
    captured: dict[str, Any] = {}

    def fake_estimate(targets: list[str], settings: Any) -> dict[str, Any]:
        captured["targets"] = list(targets)
        captured["settings"] = settings
        return payload

    monkeypatch.setattr(cli, "estimate_targets", fake_estimate)

    code = cli.main(
        ["estimate", "https://example.com/a", "https://example.com/b", "--json"]
    )
    out = json.loads(capsys.readouterr().out)

    assert code == 0
    assert out["summary"] == payload["summary"]
    assert out["pricing_note"] == payload["pricing_note"]
    assert out["data_destination"] == payload["data_destination"]
    assert captured["targets"] == ["https://example.com/a", "https://example.com/b"]
    assert captured["settings"] is not None


def test_cli_estimate_human_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        cli, "estimate_targets", lambda targets, settings: _fake_estimate_payload()
    )

    code = cli.main(["estimate", "https://example.com/a"])
    out = capsys.readouterr().out

    assert code == 0
    assert "共 5 个目标" in out
    assert "已有缓存（免费）: 1" in out
    assert "可直接抓取（免费）: 2" in out
    assert "可能需付费转录: 1" in out
    assert "无法识别: 1" in out
    assert "隐私去向:" in out and "api.deepseek.com" in out
    assert "估价说明:" in out and "0.0036" in out


# ---------- cli distill ----------


def test_cli_distill_free_blocks_paid_calls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-test-should-not-be-used")
    md_path = tmp_path / "原文.md"
    md_path.write_text(_md_text(), encoding="utf-8")

    code = cli.main(["distill", str(md_path), "--free", "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert code == 1
    assert payload["error_code"] == E_PAID_BLOCKED
    assert "去掉 --free" in payload["next_step"]
    assert md_path.read_text(encoding="utf-8") == _md_text(), "失败不应改动原文"


def test_cli_distill_reports_validate_note_warnings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    note_text = _md_text(coverage="audio_only")
    seen: dict[str, Any] = {}

    async def fake_distill(
        md_path: Path,
        settings: Any,
        *,
        template_name: str = "article",
        on_overflow: str = "error",
        free_only: bool = False,
        client: Any = None,
    ) -> dict[str, Any]:
        seen.update(
            {
                "md_path": md_path,
                "settings": settings,
                "template_name": template_name,
                "on_overflow": on_overflow,
                "free_only": free_only,
            }
        )
        md_path.write_text(note_text, encoding="utf-8")
        return {
            "ok": True,
            "mode": "distilled",
            "saved_path": str(md_path),
            "paid_service_used": "llm:api.deepseek.com",
        }

    monkeypatch.setattr(cli, "distill_markdown", fake_distill)
    monkeypatch.setenv("LLM_API_KEY", "sk-real-key")
    md_path = tmp_path / "原文.md"
    md_path.write_text(note_text, encoding="utf-8")

    code = cli.main(
        ["distill", str(md_path), "--template", "analysis", "--overflow", "chunk", "--json"]
    )
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert seen["md_path"] == md_path
    assert seen["template_name"] == "analysis"
    assert seen["on_overflow"] == "chunk"
    assert seen["free_only"] is False
    assert payload["max_chars"] == cli.DEFAULT_MAX_CHARS
    assert payload["saved_path"] == str(md_path)
    assert payload["paid_service_used"] == "llm:api.deepseek.com"
    assert any("覆盖说明" in warning for warning in payload["warnings"])
