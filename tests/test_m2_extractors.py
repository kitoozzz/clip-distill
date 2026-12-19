"""M2 提取器自检：元信息缓存与付费服务记账，全部走 mock，不碰真实网络与 ASR。"""
from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from clip_distill.cache import (
    read_meta_cache,
    write_meta_cache,
    write_text_cache,
)
from clip_distill.errors import E_ASR_KEY_MISSING, ClipError
from clip_distill.extractors import base as xbase
from clip_distill.extractors.local import LocalExtractor
from clip_distill.extractors.web import WebExtractor

WECHAT_URL = "https://mp.weixin.qq.com/s/m2-meta-cache"
WECHAT_HTML = """<html><head><title>公众号文章标题</title>
<script>
var msg_title = '公众号文章标题';
var nickname = htmlDecode("公众号作者");
</script></head><body>
<div id="js_content">
<p>第一段公众号正文，用来验证抓取成功后标题与作者会被完整写入元信息缓存。</p>
<p>第二段公众号正文，补足长度，避免被判定为正文过短而抓取失败。</p>
<p>第三段公众号正文，说明二次抓取应当直接命中缓存，不再发起网络请求。</p>
</div></body></html>"""

ASR_TEXT = "云端语音转录文本"


def _settings(tmp_path: Path, **overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "cache_dir": tmp_path / "cache",
        "ytdlp_cookies_file": None,
        "ytdlp_cookies_from_browser": "",
        "asr_api_key": "test-key",
        "asr_api_base": "https://api.siliconflow.cn/v1",
        "asr_model": "test-model",
        "asr_concurrency": 2,
        "dtk_api_url": "",
        "dtk_api_key": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _response(
    status: int, text: str = "", url: str = "https://example.com/"
) -> httpx.Response:
    return httpx.Response(status, text=text, request=httpx.Request("GET", url))


def _json_response(
    payload: dict[str, str], url: str = "https://api.siliconflow.cn/v1"
) -> httpx.Response:
    return httpx.Response(200, json=payload, request=httpx.Request("POST", url))


def _fake_ffmpeg(argv: list[str], **_kwargs: object) -> SimpleNamespace:
    """模拟 ffmpeg 的 segment 输出，让转录流程能跑完而不真调外部程序。"""
    out_dir = Path(argv[-1]).parent
    (out_dir / "seg_000.mp3").write_bytes(b"segment")
    return SimpleNamespace(returncode=0, stderr="")


def _source_key(url: str, platform: str) -> str:
    return f"{platform}:{hashlib.sha1(url.encode()).hexdigest()[:12]}"


def test_web_cache_hit_keeps_title_and_author(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    client = MagicMock()
    client.get = AsyncMock(return_value=_response(200, WECHAT_HTML, WECHAT_URL))

    first = asyncio.run(
        WebExtractor().extract(
            WECHAT_URL,
            preview=False,
            free_only=True,
            settings=settings,
            client=client,
        )
    )
    second = asyncio.run(
        WebExtractor().extract(
            WECHAT_URL,
            preview=False,
            free_only=True,
            settings=settings,
            client=client,
        )
    )

    assert first.title == "公众号文章标题"
    assert first.author == "公众号作者"
    assert first.cached is False
    assert client.get.await_count == 1, "二次抓取必须走缓存，不再发网络请求"

    assert second.cached is True
    assert second.title == "公众号文章标题"
    assert second.author == "公众号作者"
    assert second.url == WECHAT_URL
    assert "第一段公众号正文" in second.text


def test_web_meta_cache_round_trip_across_new_extractor(tmp_path: Path) -> None:
    """换一个提取器实例（模拟进程重启）后，缓存里的标题与作者依然在。"""
    settings = _settings(tmp_path)
    client = MagicMock()
    client.get = AsyncMock(return_value=_response(200, WECHAT_HTML, WECHAT_URL))
    asyncio.run(
        WebExtractor().extract(
            WECHAT_URL,
            preview=False,
            free_only=True,
            settings=settings,
            client=client,
        )
    )

    meta = read_meta_cache(settings.cache_dir, _source_key(WECHAT_URL, "wechat"))
    assert meta is not None
    assert meta["title"] == "公众号文章标题"
    assert meta["author"] == "公众号作者"
    assert meta["coverage"] == "full"
    assert meta["missing_reason"] == ""


def test_cloud_asr_marks_paid_service_then_audio_cache_is_free(tmp_path: Path) -> None:
    media = tmp_path / "audio.mp3"
    media.write_bytes(b"fake-audio")
    settings = _settings(tmp_path)
    client = MagicMock()
    client.post = AsyncMock(return_value=_json_response({"text": ASR_TEXT}))

    with (
        patch.object(xbase.shutil, "which", return_value="/usr/bin/ffmpeg"),
        patch.object(xbase.subprocess, "run", side_effect=_fake_ffmpeg),
    ):
        first = asyncio.run(
            LocalExtractor().extract(
                str(media),
                preview=False,
                free_only=False,
                settings=settings,
                client=client,
            )
        )

    assert first.text == ASR_TEXT
    assert first.paid_service_used == "asr:api.siliconflow.cn"
    assert client.post.await_count == 1

    # 删掉按来源标识存的正文缓存，只留音频 SHA-256 缓存，模拟换个标题重新抓。
    for path in settings.cache_dir.glob("*.txt"):
        if not path.name.startswith("audio_"):
            path.unlink()

    second = asyncio.run(
        LocalExtractor().extract(
            str(media),
            preview=False,
            free_only=False,
            settings=settings,
            client=client,
        )
    )

    assert second.text == ASR_TEXT
    assert second.cached is False
    assert second.paid_service_used == "", "命中音频 SHA-256 缓存不得记账为付费"
    assert client.post.await_count == 1, "命中音频缓存时绝不能再调 ASR"


def test_transcribe_media_with_meta_cache_hit_returns_empty_paid(
    tmp_path: Path,
) -> None:
    media = tmp_path / "audio.mp3"
    media.write_bytes(b"fake-audio")
    settings = _settings(tmp_path)
    client = MagicMock()
    client.post = AsyncMock(return_value=_json_response({"text": ASR_TEXT}))

    with (
        patch.object(xbase.shutil, "which", return_value="/usr/bin/ffmpeg"),
        patch.object(xbase.subprocess, "run", side_effect=_fake_ffmpeg),
    ):
        paid = asyncio.run(
            xbase.transcribe_media_with_meta(
                media, settings, client, free_only=False
            )
        )
        free = asyncio.run(
            xbase.transcribe_media_with_meta(media, settings, client, free_only=True)
        )

    assert paid == (ASR_TEXT, "asr:api.siliconflow.cn")
    assert free == (ASR_TEXT, ""), "--free 下命中缓存也必须照常可用且不记账"


def test_corrupt_meta_cache_does_not_crash(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_key = _source_key(WECHAT_URL, "wechat")
    write_text_cache(settings.cache_dir, source_key, "缓存里的公众号正文")
    meta_path = write_meta_cache(
        settings.cache_dir, source_key, {"title": "旧标题", "author": "旧作者"}
    )
    meta_path.write_text("{ 这不是 JSON", encoding="utf-8")

    assert read_meta_cache(settings.cache_dir, source_key) is None

    client = MagicMock()
    client.get = AsyncMock(side_effect=AssertionError("命中缓存时不应再发网络请求"))
    result = asyncio.run(
        WebExtractor().extract(
            WECHAT_URL,
            preview=False,
            free_only=True,
            settings=settings,
            client=client,
        )
    )

    assert result.cached is True
    assert result.text == "缓存里的公众号正文"
    assert result.title == "", "元信息损坏时标题降级为空串而不是崩掉"
    assert result.author == ""
    client.get.assert_not_called()


def test_meta_cache_ignores_non_dict_and_missing_file(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_key = "web:notexist"
    assert read_meta_cache(settings.cache_dir, source_key) is None

    meta_path = write_meta_cache(settings.cache_dir, source_key, {"title": "标题"})
    meta_path.write_text('["不是对象"]', encoding="utf-8")
    assert read_meta_cache(settings.cache_dir, source_key) is None


def test_legacy_text_cache_without_meta_degrades_to_empty_title(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    source_key = _source_key(WECHAT_URL, "wechat")
    write_text_cache(settings.cache_dir, source_key, "老版本留下的纯文本缓存内容")

    client = MagicMock()
    client.get = AsyncMock()
    result = asyncio.run(
        WebExtractor().extract(
            WECHAT_URL,
            preview=False,
            free_only=True,
            settings=settings,
            client=client,
        )
    )

    assert result.cached is True
    assert result.title == ""
    assert result.author == ""
    assert result.url == WECHAT_URL
    assert result.text == "老版本留下的纯文本缓存内容"
    client.get.assert_not_called()


@pytest.mark.parametrize("free_only", [True, False])
def test_local_extractor_cache_hit_never_reports_paid(
    tmp_path: Path, free_only: bool
) -> None:
    media = tmp_path / "audio.mp3"
    media.write_bytes(b"fake-audio")
    settings = _settings(tmp_path)
    digest = hashlib.sha256(b"fake-audio").hexdigest()
    write_text_cache(settings.cache_dir, f"local:{digest[:12]}", "已有本地转录")

    client = MagicMock()
    client.post = AsyncMock(side_effect=AssertionError("命中缓存时不应调用 ASR"))
    result = asyncio.run(
        LocalExtractor().extract(
            str(media),
            preview=False,
            free_only=free_only,
            settings=settings,
            client=client,
        )
    )

    assert result.cached is True
    assert result.paid_service_used == ""
    client.post.assert_not_called()


class _FakeLocalAsrClient:
    """记录参数与请求的假 AsyncClient，用来断言本机 ASR 绕过代理且不带 Key。"""

    instances: ClassVar[list[_FakeLocalAsrClient]] = []

    def __init__(self, **kwargs: object) -> None:
        self.kwargs = kwargs
        self.posts: list[tuple[str, dict[str, object]]] = []
        self.closed = False
        type(self).instances.append(self)

    async def post(self, url: str, **kwargs: object) -> httpx.Response:
        self.posts.append((url, kwargs))
        return _json_response({"text": ASR_TEXT}, url)

    async def aclose(self) -> None:
        self.closed = True


def test_local_asr_is_free_without_key_and_bypasses_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    media = tmp_path / "audio.mp3"
    media.write_bytes(b"local-free-audio")
    settings = _settings(
        tmp_path,
        asr_api_base="http://127.0.0.1:9000/v1",
        asr_api_key="",
    )
    _FakeLocalAsrClient.instances = []
    monkeypatch.setattr(xbase.httpx, "AsyncClient", _FakeLocalAsrClient)
    shared_client = MagicMock()
    shared_client.post = AsyncMock(side_effect=AssertionError("本机 ASR 必须用独立客户端"))

    with (
        patch.object(xbase.shutil, "which", return_value="/usr/bin/ffmpeg"),
        patch.object(xbase.subprocess, "run", side_effect=_fake_ffmpeg),
    ):
        text, paid = asyncio.run(
            xbase.transcribe_media_with_meta(
                media, settings, shared_client, free_only=True
            )
        )

    assert text == ASR_TEXT
    assert paid == "", "本机免费 ASR 不得计入付费服务"
    assert len(_FakeLocalAsrClient.instances) == 1
    fake = _FakeLocalAsrClient.instances[0]
    assert fake.kwargs["trust_env"] is False
    assert fake.closed is True
    url, kwargs = fake.posts[0]
    assert url == "http://127.0.0.1:9000/v1/audio/transcriptions"
    assert "Authorization" not in kwargs["headers"]
    shared_client.post.assert_not_called()


def test_local_asr_service_down_reports_actionable_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    media = tmp_path / "audio.mp3"
    media.write_bytes(b"local-down-audio")
    settings = _settings(
        tmp_path,
        asr_api_base="http://127.0.0.1:9000/v1",
        asr_api_key="",
    )

    class _DownClient(_FakeLocalAsrClient):
        async def post(self, url: str, **kwargs: object) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=httpx.Request("POST", url))

    monkeypatch.setattr(xbase.httpx, "AsyncClient", _DownClient)
    monkeypatch.setattr(xbase.asyncio, "sleep", AsyncMock())

    with (
        patch.object(xbase.shutil, "which", return_value="/usr/bin/ffmpeg"),
        patch.object(xbase.subprocess, "run", side_effect=_fake_ffmpeg),
        pytest.raises(ClipError) as exc,
    ):
        asyncio.run(
            xbase.transcribe_media_with_meta(
                media, settings, MagicMock(), free_only=True
            )
        )

    assert exc.value.code == E_ASR_KEY_MISSING
    assert "本地语音识别调用失败" in exc.value.message
    assert "启动" in exc.value.next_step
