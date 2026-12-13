"""scripts/douyin.py 轻量自检测试（mock httpx / yt_dlp，不依赖外网与真实服务）。"""
from __future__ import annotations

import asyncio
import hashlib
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import douyin, fetch  # noqa: E402

VIDEO = "https://www.douyin.com/video/7312345678901234567"
KEY = "douyin:7312345678901234567"
PAYLOAD = {"code": 200, "data": {
    "aweme_id": "7312345678901234567",
    "desc": "抖音测试文案",
    "author": {"nickname": "测试作者"},
    "duration": 15000,
    "video": {"play_addr": {"url_list": ["https://media.example/video.mp4"]}},
}}


class FakeResp:
    def __init__(self, payload=None, content=b""):
        self.payload, self.content = payload, content

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self.payload


class FakeClient:
    def __init__(self, payload=None, media=b"fake-audio"):
        self.payload, self.media, self.urls = payload, media, []

    async def get(self, url, **kw):
        self.urls.append((str(url), kw))
        if "/api/hybrid/video_data" in str(url) or "/api/v1/" in str(url):
            return FakeResp(payload=self.payload)
        return FakeResp(content=self.media)


class FakeYDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        if download:
            Path(self.opts["outtmpl"].replace("%(ext)s", "m4a")).write_bytes(b"ytdlp-audio")
        return {"id": "9001", "title": "降级标题", "uploader": "降级作者", "duration": 42}


def run(coro):
    return asyncio.run(coro)


def test_is_douyin() -> None:
    assert douyin.is_douyin("https://www.douyin.com/video/1")
    assert douyin.is_douyin("https://v.douyin.com/abc123/")
    assert douyin.is_douyin("https://www.iesdouyin.com/share/video/1")
    assert douyin.is_douyin("https://sub.douyin.com/x")
    assert not douyin.is_douyin("https://douyin.com.evil.com/x")
    assert not douyin.is_douyin("https://example.com/?u=douyin.com")


def test_dtk_preview() -> None:
    client = FakeClient(PAYLOAD)
    with tempfile.TemporaryDirectory() as cache, \
         patch.object(douyin, "load_dotenv"), \
         patch.dict("os.environ", {"DTK_API_URL": "http://dtk.local", "DTK_API_KEY": ""}), \
         patch.object(fetch, "CACHE_DIR", Path(cache)):
        out = run(douyin.fetch_douyin(VIDEO, True, client))
    assert out["source_key"] == KEY and out["platform"] == "douyin"
    assert out["title"] == "抖音测试文案" and out["author"] == "测试作者"
    assert out["duration"] == 15 and out["url"] == VIDEO
    assert out["description"].startswith("抖音测试文案")
    assert "text" not in out and "cached" not in out
    url, kw = client.urls[0]
    assert url == "http://dtk.local/api/hybrid/video_data"
    assert kw["params"] == {"url": VIDEO, "minimal": "false"}


def test_dtk_full_uses_api_text() -> None:
    payload = {"data": {**PAYLOAD["data"], "transcript": "接口字幕文本"}}
    client = FakeClient(payload)
    with tempfile.TemporaryDirectory() as cache, \
         patch.object(douyin, "load_dotenv"), \
         patch.dict("os.environ", {"DTK_API_URL": "http://dtk.local", "DTK_API_KEY": ""}), \
         patch.object(fetch, "CACHE_DIR", Path(cache)):
        out = run(douyin.fetch_douyin(VIDEO, False, client))
        assert fetch.read_cache(KEY) == "接口字幕文本"
    assert out["text"] == "接口字幕文本" and out["cached"] is False
    assert len(client.urls) == 1, "已有字幕时不应再下载音频"


def test_dtk_full_transcribe_and_cleanup() -> None:
    seen: dict[str, Path] = {}

    async def fake_asr(path, client):
        seen["dir"] = Path(path).parent
        assert Path(path).read_bytes() == b"fake-audio"
        return "转写文本"

    client = FakeClient(PAYLOAD)
    with tempfile.TemporaryDirectory() as cache, \
         patch.object(douyin, "load_dotenv"), \
         patch.dict("os.environ", {"DTK_API_URL": "http://dtk.local", "DTK_API_KEY": ""}), \
         patch.object(fetch, "CACHE_DIR", Path(cache)):
        out = run(douyin.fetch_douyin(VIDEO, False, client, fake_asr))
        assert fetch.read_cache(KEY) == "转写文本"
    assert out["text"] == "转写文本" and out["duration"] == 15
    assert client.urls[1][0] == "https://media.example/video.mp4"
    assert not seen["dir"].exists(), "临时音频目录未被自动清理"


def test_fallback_without_dtk() -> None:
    client = FakeClient()
    with tempfile.TemporaryDirectory() as cache, \
         patch.dict("os.environ", {"DTK_API_URL": ""}), \
         patch.object(fetch, "CACHE_DIR", Path(cache)), \
         patch.object(douyin.yt_dlp, "YoutubeDL", FakeYDL):
        preview = run(douyin.fetch_douyin(VIDEO, True, client))
        assert preview["source_key"] == "douyin:9001"
        assert preview["title"] == "降级标题" and preview["author"] == "降级作者"
        assert preview["duration"] == 42 and preview["description"] == "降级标题"
        assert client.urls == [], "未配置 DTK 时不应请求接口"

        async def fake_asr(path, c):
            assert Path(path).read_bytes() == b"ytdlp-audio"
            return "ytdlp 转写文本"

        full = run(douyin.fetch_douyin(VIDEO, False, client, fake_asr))
        assert full["text"] == "ytdlp 转写文本" and fetch.read_cache("douyin:9001")


def test_cache_hit_skips_media() -> None:
    client = FakeClient(PAYLOAD)
    with tempfile.TemporaryDirectory() as cache, \
         patch.object(douyin, "load_dotenv"), \
         patch.dict("os.environ", {"DTK_API_URL": "http://dtk.local", "DTK_API_KEY": ""}), \
         patch.object(fetch, "CACHE_DIR", Path(cache)):
        fetch.write_cache(KEY, "已有缓存文本")
        out = run(douyin.fetch_douyin(VIDEO, False, client))
    assert out["cached"] is True and out["text"] == "已有缓存文本"
    assert len(client.urls) == 1, "缓存命中时不应下载音频"


def test_source_key_falls_back_to_url_sha1() -> None:
    payload = {"data": {k: v for k, v in PAYLOAD["data"].items() if k != "aweme_id"}}
    client = FakeClient(payload)
    with tempfile.TemporaryDirectory() as cache, \
         patch.object(douyin, "load_dotenv"), \
         patch.dict("os.environ", {"DTK_API_URL": "http://dtk.local", "DTK_API_KEY": ""}), \
         patch.object(fetch, "CACHE_DIR", Path(cache)):
        out = run(douyin.fetch_douyin(VIDEO, True, client))
    assert out["source_key"] == f"douyin:{hashlib.sha1(VIDEO.encode()).hexdigest()[:12]}"


def test_dtk_v5_and_custom_path() -> None:
    v5_payload = {"success": True, "data": {
        "aweme_id": "8888", "caption": "v5文案标题", "author": {"display_name": "v5作者"},
        "media": {"video_no_watermark": "https://media.example/v5.mp4", "duration": 20000},
    }}
    client = FakeClient(v5_payload)
    with tempfile.TemporaryDirectory() as cache, \
         patch.dict("os.environ", {"DTK_API_URL": "http://dtk.local:8000", "DTK_API_KEY": "dtk_secret"}), \
         patch.object(fetch, "CACHE_DIR", Path(cache)):
        out = run(douyin.fetch_douyin(VIDEO, True, client))
    assert out["source_key"] == "douyin:8888" and out["title"] == "v5文案标题" and out["author"] == "v5作者" and out["duration"] == 20
    url, kw = client.urls[0]
    assert url == "http://dtk.local:8000/api/v1/douyin/video"
    assert kw["params"] == {"url": VIDEO, "wait": "15"}
    assert kw["headers"] == {"Authorization": "Bearer dtk_secret"}

    v5_audio_only = {"success": True, "data": {"id": "8889", "caption": "纯音频", "media": {"audio": {"play_url": "https://media.example/a.mp3"}}}}
    assert douyin._pick(v5_audio_only, True)["media"] == "https://media.example/a.mp3"

    client2 = FakeClient(v5_payload)
    with tempfile.TemporaryDirectory() as cache, \
         patch.dict("os.environ", {"DTK_API_URL": "http://dtk.local:8000/api/v1/custom/parse", "DTK_API_KEY": ""}), \
         patch.object(fetch, "CACHE_DIR", Path(cache)):
        run(douyin.fetch_douyin(VIDEO, True, client2))
    assert client2.urls[0][0] == "http://dtk.local:8000/api/v1/custom/parse"


if __name__ == "__main__":
    test_is_douyin()
    test_dtk_preview()
    test_dtk_full_uses_api_text()
    test_dtk_full_transcribe_and_cleanup()
    test_fallback_without_dtk()
    test_cache_hit_skips_media()
    test_source_key_falls_back_to_url_sha1()
    test_dtk_v5_and_custom_path()
    print("ALL TESTS PASSED")
