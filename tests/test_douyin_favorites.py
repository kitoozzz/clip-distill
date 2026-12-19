"""抖音收藏夹薄封装自检：只调 DTK v5 原生接口，复用配置、绕代理与脱敏。"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from clip_distill import cli, douyin_favorites
from clip_distill.config import Settings
from clip_distill.douyin_favorites import fetch_favorites
from clip_distill.errors import E_DOUYIN_403, E_NO_MEDIA, ClipError


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "dtk_api_url": "http://127.0.0.1:8000",
        "dtk_api_key": "dtk_secret_key_123456",
    }
    values.update(overrides)
    return Settings(**values)


def test_favorites_collections_calls_dtk_endpoint_with_bearer() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["path"] = request.url.path
        captured["params"] = dict(request.url.params)
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(
            200,
            json={"code": 200, "data": [{"collection_id": "c1", "name": "我的收藏"}]},
            request=request,
        )

    async def run() -> dict[str, Any]:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            return await fetch_favorites(
                "collections",
                _settings(),
                identity="identity-1",
                extra_params={"count": "20"},
                client=client,
            )

    payload = asyncio.run(run())

    assert payload["ok"] is True
    assert payload["action"] == "collections"
    assert payload["endpoint"] == "/api/v1/douyin/user/collections"
    assert captured["path"] == "/api/v1/douyin/user/collections"
    assert captured["params"]["identity"] == "identity-1"
    assert captured["params"]["count"] == "20"
    assert captured["auth"] == "Bearer dtk_secret_key_123456"
    assert payload["data"]["data"][0]["collection_id"] == "c1"


def test_favorites_collection_maps_id_and_derives_root() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["params"] = dict(request.url.params)
        return httpx.Response(200, json={"data": []}, request=request)

    async def run() -> dict[str, Any]:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            return await fetch_favorites(
                "collection",
                _settings(dtk_api_url="http://127.0.0.1:8000/api/v1/douyin/video"),
                collection_id="c123",
                client=client,
            )

    asyncio.run(run())

    assert captured["path"] == "/api/v1/douyin/collection"
    assert captured["params"]["collection_id"] == "c123"


def test_favorites_collection_requires_id() -> None:
    with pytest.raises(ClipError) as exc:
        asyncio.run(fetch_favorites("collection", _settings()))

    assert exc.value.code == E_NO_MEDIA
    assert "--id" in exc.value.message
    assert "collections" in exc.value.next_step


def test_favorites_missing_dtk_url_reports_setup_guidance() -> None:
    with pytest.raises(ClipError) as exc:
        asyncio.run(fetch_favorites("bookmarks", _settings(dtk_api_url="")))

    assert exc.value.code == E_NO_MEDIA
    assert "DTK_API_URL" in exc.value.message
    assert "docs/dtk-setup.md" in exc.value.next_step


def test_favorites_local_endpoint_bypasses_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    created: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            created.update(kwargs)
            self.closed = False

        async def get(self, url: str, **kwargs: Any) -> httpx.Response:
            created["url"] = url
            return httpx.Response(
                200,
                json={"data": []},
                request=httpx.Request("GET", url),
            )

        async def aclose(self) -> None:
            self.closed = True

    monkeypatch.setattr(douyin_favorites.httpx, "AsyncClient", FakeClient)

    payload = asyncio.run(fetch_favorites("bookmarks", _settings()))

    assert payload["ok"] is True
    assert created["trust_env"] is False
    assert created["follow_redirects"] is True
    assert created["url"] == "http://127.0.0.1:8000/api/v1/douyin/user/bookmarks"


def test_favorites_403_error_redacts_secret() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "error": {
                    "code": "FORBIDDEN_SCOPE",
                    "message": "denied: dtk_leak_abcdef123456 / Bearer sk-secret-123456",
                }
            },
            request=request,
        )

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            await fetch_favorites("bookmarks", _settings(), client=client)

    with pytest.raises(ClipError) as exc:
        asyncio.run(run())

    assert exc.value.code == E_DOUYIN_403
    assert "403" in exc.value.message
    assert "FORBIDDEN_SCOPE" in exc.value.message
    assert "dtk_leak_abcdef123456" not in exc.value.message
    assert "sk-secret-123456" not in exc.value.message
    assert "***" in exc.value.message
    assert "docs/dtk-setup.md" in exc.value.next_step


def test_cli_favorites_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: dict[str, Any] = {}

    async def fake_fetch(action: str, settings: Any, **kwargs: Any) -> dict[str, Any]:
        calls["action"] = action
        calls["settings"] = settings
        calls.update(kwargs)
        return {
            "ok": True,
            "action": action,
            "endpoint": "/api/v1/douyin/user/bookmarks",
            "data": {"data": [{"aweme_id": "7301", "title": "收藏的视频"}]},
        }

    monkeypatch.setattr(cli, "fetch_favorites", fake_fetch)

    code = cli.main(
        [
            "douyin-favorites",
            "bookmarks",
            "--identity",
            "identity-9",
            "--params",
            '{"count": 20}',
            "--json",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["ok"] is True
    assert payload["data"]["data"][0]["title"] == "收藏的视频"
    assert calls["action"] == "bookmarks"
    assert calls["collection_id"] == ""
    assert calls["identity"] == "identity-9"
    assert calls["extra_params"] == {"count": "20"}


def test_cli_favorites_human_lists_items(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake_fetch(action: str, settings: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            "ok": True,
            "action": action,
            "endpoint": "/api/v1/douyin/collection",
            "data": {
                "data": [
                    {
                        "aweme_id": "7301",
                        "title": "第一条收藏",
                        "author": {"nickname": "某作者"},
                    }
                ]
            },
        }

    monkeypatch.setattr(cli, "fetch_favorites", fake_fetch)

    code = cli.main(["douyin-favorites", "collection", "--id", "c1"])
    out = capsys.readouterr().out

    assert code == 0
    assert "第一条收藏" in out
    assert "某作者" in out
    assert "(7301)" in out
