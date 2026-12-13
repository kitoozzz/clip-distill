"""scripts/fetch.py 轻量自检测试（不依赖外网与真实 ASR 密钥）。"""
from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import fetch  # noqa: E402


def test_url_detection() -> None:
    assert fetch.is_bili("https://www.bilibili.com/video/BV1xx411c7mD")
    assert fetch.is_bili("https://b23.tv/abc123")
    assert not fetch.is_bili("https://example.com/?u=bilibili.com")
    assert fetch.is_wechat("https://mp.weixin.qq.com/s/xyz")
    assert not fetch.is_wechat("https://example.com/mp.weixin.qq.com")


def test_parse_subtitle_text() -> None:
    bcc = '{"body":[{"content":"第一句"},{"content":"第二句"}]}'
    assert fetch.parse_subtitle_text(bcc) == "第一句\n第二句"
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<b>你好</b>\n\n00:00:02.000 --> 00:00:03.000\n你好\n世界\n"
    assert fetch.parse_subtitle_text(vtt) == "你好\n世界"


def test_extract_wechat_fields() -> None:
    html = (
        "<html><head><meta property=\"og:title\" content=\"测试公众号文章\"></head>"
        "<body><script>var nickname = htmlDecode(\"测试号\");</script>"
        "<div id=\"js_content\">这是一段超过四十个字符的微信公众号测试正文内容，用来验证提取逻辑是否正常工作。</div>"
        "<script></script></body></html>"
    )
    title, author, text = fetch.extract_web_fields(html, "https://mp.weixin.qq.com/s/test")
    assert title == "测试公众号文章"
    assert author == "测试号"
    assert "微信公众号测试正文" in text


def test_transcribe_media_concurrency_and_cleanup(monkeypatch_env: dict[str, str] | None = None) -> None:
    created_dirs: list[Path] = []

    def fake_run(cmd, capture_output=True, text=True):
        assert "-ac" in cmd and "1" in cmd and "-ar" in cmd and "16000" in cmd and "32k" in cmd
        out_dir = Path(cmd[-1]).parent
        created_dirs.append(out_dir)
        (out_dir / "seg_000.mp3").write_bytes(b"seg0")
        (out_dir / "seg_001.mp3").write_bytes(b"seg1")
        return MagicMock(returncode=0, stderr="")

    async def fake_post(url, headers=None, data=None, files=None, timeout=None):
        fname = files["file"][0]
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json = MagicMock(return_value={"text": f"文本-{fname}"})
        return resp

    client = MagicMock()
    client.post = AsyncMock(side_effect=fake_post)
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f, \
         patch.dict("os.environ", {"ASR_API_KEY": "test-key", "ASR_CONCURRENCY": "2"}), \
         patch.object(fetch.shutil, "which", return_value="ffmpeg"), \
         patch.object(fetch.subprocess, "run", side_effect=fake_run):
        text = asyncio.run(fetch.transcribe_media(Path(f.name), client))

    assert text == "文本-seg_000.mp3\n文本-seg_001.mp3"
    assert created_dirs and not created_dirs[0].exists(), "临时音频目录未被自动清理"


def test_fetch_one_routes_douyin() -> None:
    import douyin

    fake = AsyncMock(return_value={"source_key": "douyin:1", "platform": "douyin", "text": "ok", "cached": False})
    with patch.object(douyin, "fetch_douyin", fake):
        out = asyncio.run(fetch.fetch_one("https://v.douyin.com/abc/", False, MagicMock()))
    assert out["source_key"] == "douyin:1"
    assert fake.await_args.kwargs["transcribe_fn"] is fetch.transcribe_media


if __name__ == "__main__":
    test_url_detection()
    test_parse_subtitle_text()
    test_extract_wechat_fields()
    test_transcribe_media_concurrency_and_cleanup()
    test_fetch_one_routes_douyin()
    print("ALL TESTS PASSED")
