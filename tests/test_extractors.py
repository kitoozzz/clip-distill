"""提取器契约自检：全部走 mock，不发起真实网络请求、不调用真实 ASR。"""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from clip_distill.cache import hash_file_sha256, write_audio_cache
from clip_distill.errors import (
    E_COOKIE_INVALID,
    E_COOKIE_LOCKED,
    E_DOUYIN_403,
    E_NO_MEDIA,
    E_PAID_BLOCKED,
    E_UNSUPPORTED_TARGET,
    E_WECHAT_BLOCKED,
    ClipError,
)
from clip_distill.extractors import base as xbase
from clip_distill.extractors import douyin, extract_one
from clip_distill.extractors.bilibili import BilibiliExtractor
from clip_distill.extractors.douyin import DouyinExtractor, _aweme_from_url, _extract_douyin_url
from clip_distill.extractors.web import WebExtractor

ARTICLE_HTML = """<html><head><title>公开文章标题</title></head><body>
<article>
<h1>公开文章标题</h1>
<p>第一段正文，用来验证 trafilatura 能把公开网页正文完整抽出来。</p>
<p>第二段正文，补充足够长度，避免被判定为正文过短而失败。</p>
<p>第三段正文，说明这套采集路径完全不需要 ffmpeg 和任何 API Key。</p>
</article></body></html>"""

VTT = (
    "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<b>字幕第一句</b>\n\n"
    "00:00:02.000 --> 00:00:03.000\n字幕第二句\n"
)


def _settings(tmp_path: Path, **overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "cache_dir": tmp_path / "cache",
        "ytdlp_cookies_file": None,
        "ytdlp_cookies_from_browser": "",
        "asr_api_key": "",
        "asr_api_base": "https://asr.example/v1",
        "asr_model": "test-model",
        "asr_concurrency": 2,
        "dtk_api_url": "",
        "dtk_api_key": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _response(status: int, text: str = "", url: str = "https://example.com/") -> httpx.Response:
    return httpx.Response(status, text=text, request=httpx.Request("GET", url))


def test_web_extractor_public_page_needs_no_key(tmp_path: Path) -> None:
    client = MagicMock()
    client.get = AsyncMock(return_value=_response(200, ARTICLE_HTML))

    result = asyncio.run(
        WebExtractor().extract(
            "https://example.com/post",
            preview=False,
            free_only=True,
            settings=_settings(tmp_path),
            client=client,
        )
    )

    assert result.platform == "web"
    assert result.content_type == "article"
    assert result.coverage == "full"
    assert result.partial is False
    assert "第一段正文" in result.text
    assert result.source_key.startswith("web:")


def test_web_extractor_wechat_blocked(tmp_path: Path) -> None:
    blocked = "<html><body><p>环境异常，请完成验证后再访问</p></body></html>"
    client = MagicMock()
    client.get = AsyncMock(
        return_value=_response(200, blocked, "https://mp.weixin.qq.com/s/blocked")
    )

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            WebExtractor().extract(
                "https://mp.weixin.qq.com/s/blocked",
                preview=False,
                free_only=False,
                settings=_settings(tmp_path),
                client=client,
            )
        )
    assert exc.value.code == E_WECHAT_BLOCKED


def test_bilibili_multi_page_source_key_does_not_collide(tmp_path: Path) -> None:
    info = {
        "id": "BV1xx411c7mD",
        "title": "多 P 视频",
        "uploader": "UP主",
        "duration": 300,
        "playlist_index": 1,
        "subtitles": {"zh-CN": [{"url": "https://example.com/sub.vtt"}]},
    }
    client = MagicMock()
    client.get = AsyncMock(return_value=_response(200, VTT, "https://example.com/sub.vtt"))

    with patch(
        "clip_distill.extractors.bilibili.extract_info_async",
        AsyncMock(return_value=info),
    ):
        first = asyncio.run(
            BilibiliExtractor().extract(
                "https://www.bilibili.com/video/BV1xx411c7mD",
                preview=False,
                free_only=False,
                settings=_settings(tmp_path),
                client=client,
            )
        )
        second = asyncio.run(
            BilibiliExtractor().extract(
                "https://www.bilibili.com/video/BV1xx411c7mD?p=2",
                preview=False,
                free_only=False,
                settings=_settings(tmp_path),
                client=client,
            )
        )

    assert first.source_key == "bili:BV1xx411c7mD"
    assert second.source_key == "bili:BV1xx411c7mD_p2"
    assert first.source_key != second.source_key
    assert second.coverage == "audio_only"
    assert "未分析视频画面" in second.missing_reason


def test_bilibili_without_subtitle_passes_free_only(tmp_path: Path) -> None:
    info = {"id": "BV1yy", "title": "无字幕分集", "duration": 60, "subtitles": {}}
    blocked = ClipError(E_PAID_BLOCKED, "当前为免费模式，已阻止调用云端语音转录", "去掉 --free")
    transcribe = AsyncMock(side_effect=blocked)
    client = MagicMock()
    client.get = AsyncMock()

    with (
        patch("clip_distill.extractors.bilibili.extract_info_async", AsyncMock(return_value=info)),
        patch(
            "clip_distill.extractors.bilibili.download_media_async",
            AsyncMock(return_value=tmp_path / "media.mp3"),
        ),
        patch("clip_distill.extractors.bilibili.transcribe_media", transcribe),
        pytest.raises(ClipError) as exc,
    ):
        asyncio.run(
            BilibiliExtractor().extract(
                "https://www.bilibili.com/video/BV1yy",
                preview=False,
                free_only=True,
                settings=_settings(tmp_path),
                client=client,
            )
        )

    assert exc.value.code == E_PAID_BLOCKED
    assert transcribe.await_args.kwargs["free_only"] is True


def test_free_mode_blocks_paid_asr(tmp_path: Path) -> None:
    media = tmp_path / "audio.mp3"
    media.write_bytes(b"fake-audio")

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            xbase.transcribe_media(
                media, _settings(tmp_path), MagicMock(), free_only=True
            )
        )
    assert exc.value.code == E_PAID_BLOCKED
    assert "免费模式" in str(exc.value)


def test_audio_cache_hit_skips_asr(tmp_path: Path) -> None:
    media = tmp_path / "audio.mp3"
    media.write_bytes(b"fake-audio")
    settings = _settings(tmp_path, asr_api_key="")
    write_audio_cache(settings.cache_dir, hash_file_sha256(media), "缓存里的旧转录")

    client = MagicMock()
    client.post = AsyncMock(side_effect=AssertionError("命中缓存时绝不能再调 ASR"))

    text = asyncio.run(xbase.transcribe_media(media, settings, client, free_only=False))
    free_text = asyncio.run(xbase.transcribe_media(media, settings, client, free_only=True))

    assert text == "缓存里的旧转录"
    assert free_text == "缓存里的旧转录"
    client.post.assert_not_called()


def test_cookie_file_takes_priority(tmp_path: Path) -> None:
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    settings = _settings(
        tmp_path,
        ytdlp_cookies_file=str(cookie_file),
        ytdlp_cookies_from_browser="chrome",
    )

    opts = xbase.build_ydl_opts(settings)
    assert opts["cookiefile"] == str(cookie_file)
    assert "cookiesfrombrowser" not in opts


def test_cookie_file_missing_raises(tmp_path: Path) -> None:
    settings = _settings(tmp_path, ytdlp_cookies_file=str(tmp_path / "nope.txt"))
    with pytest.raises(ClipError) as exc:
        xbase.build_ydl_opts(settings)
    assert exc.value.code == E_COOKIE_INVALID


def test_cookie_lock_error_is_wrapped(tmp_path: Path) -> None:
    def boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("ERROR: Could not copy Chrome cookie database. See https://x")

    with (
        patch.object(xbase.yt_dlp, "YoutubeDL", side_effect=boom),
        pytest.raises(ClipError) as exc,
    ):
        asyncio.run(xbase.extract_info_async("https://www.bilibili.com/video/BV1", {}))

    assert exc.value.code == E_COOKIE_LOCKED


def test_extract_one_rejects_unsupported_target(tmp_path: Path) -> None:
    with patch(
        "clip_distill.extractors.load_settings", return_value=_settings(tmp_path)
    ), pytest.raises(ClipError) as exc:
        asyncio.run(
            extract_one("ftp://example.com/a.txt", client=MagicMock())
        )

    assert exc.value.code == E_UNSUPPORTED_TARGET


def test_douyin_dtk_403_maps_to_douyin_error(tmp_path: Path) -> None:
    settings = _settings(tmp_path, dtk_api_url="http://127.0.0.1:8000")
    client = MagicMock()
    client.get = AsyncMock(
        return_value=_response(403, "forbidden", "http://127.0.0.1:8000/api/hybrid/video_data")
    )

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            DouyinExtractor().extract(
                "https://www.douyin.com/video/7300000000000000001",
                preview=False,
                free_only=False,
                settings=settings,
                client=client,
            )
        )

    assert exc.value.code == E_DOUYIN_403
    assert "docs/dtk-setup.md" in exc.value.next_step
    # 抖音提取器已彻底移除 yt-dlp 回退
    assert not hasattr(douyin, "extract_info_async")
    assert not hasattr(douyin, "download_media_async")


def test_douyin_without_dtk_url_reports_setup_guidance(tmp_path: Path) -> None:
    settings = _settings(tmp_path, dtk_api_url="")
    client = MagicMock()
    client.get = AsyncMock(side_effect=AssertionError("未配置 DTK 时不应发网络请求"))

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            DouyinExtractor().extract(
                "https://www.douyin.com/video/7300000000000000001",
                preview=False,
                free_only=True,
                settings=settings,
                client=client,
            )
        )

    assert exc.value.code == E_NO_MEDIA
    assert "DTK_API_URL" in exc.value.message
    assert "docs/dtk-setup.md" in exc.value.next_step
    client.get.assert_not_called()


def test_douyin_dtk_auth_error_is_exposed_not_masked(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path, dtk_api_url="http://127.0.0.1:8000", dtk_api_key="bad-key"
    )
    client = MagicMock()
    client.get = AsyncMock(
        return_value=httpx.Response(
            401,
            json={"error": {"code": "UNAUTHENTICATED", "message": "invalid token"}},
            request=httpx.Request("GET", "http://127.0.0.1:8000/api/v1/douyin/video"),
        )
    )

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            DouyinExtractor().extract(
                "https://www.douyin.com/video/7300000000000000001",
                preview=False,
                free_only=False,
                settings=settings,
                client=client,
            )
        )

    assert exc.value.code == E_DOUYIN_403
    assert "401 UNAUTHENTICATED" in exc.value.message
    assert "docs/dtk-setup.md" in exc.value.next_step


def test_douyin_dtk_500_error_is_exposed_not_masked(tmp_path: Path) -> None:
    settings = _settings(tmp_path, dtk_api_url="http://127.0.0.1:8000")
    client = MagicMock()
    client.get = AsyncMock(
        return_value=httpx.Response(
            500,
            json={"error": {"code": "UPSTREAM_ERROR", "message": "upstream failed"}},
            request=httpx.Request("GET", "http://127.0.0.1:8000/api/hybrid/video_data"),
        )
    )

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            DouyinExtractor().extract(
                "https://www.douyin.com/video/7300000000000000001",
                preview=False,
                free_only=False,
                settings=settings,
                client=client,
            )
        )

    assert exc.value.code == E_NO_MEDIA
    assert "HTTP 500" in exc.value.message
    assert "UPSTREAM_ERROR" in exc.value.message
    assert "docs/dtk-setup.md" in exc.value.next_step


def test_douyin_dtk_without_media_or_text_reports_no_media(tmp_path: Path) -> None:
    settings = _settings(tmp_path, dtk_api_url="http://127.0.0.1:8000")
    payload = {
        "data": {"aweme_id": "7300000000000000001", "caption": "只有标题没有素材"}
    }
    client = MagicMock()
    client.get = AsyncMock(
        return_value=httpx.Response(
            200,
            json=payload,
            request=httpx.Request("GET", "http://127.0.0.1:8000/api/hybrid/video_data"),
        )
    )

    with pytest.raises(ClipError) as exc:
        asyncio.run(
            DouyinExtractor().extract(
                "https://www.douyin.com/video/7300000000000000001",
                preview=False,
                free_only=True,
                settings=settings,
                client=client,
            )
        )

    assert exc.value.code == E_NO_MEDIA
    assert "媒体地址" in exc.value.message
    assert "docs/dtk-setup.md" in exc.value.next_step


def test_douyin_aweme_id_from_url() -> None:
    aweme = "7300000000000000001"
    assert _aweme_from_url(f"https://www.douyin.com/video/{aweme}?x=1") == aweme
    assert _aweme_from_url("https://www.douyin.com/note/7300000000000000002") == (
        "7300000000000000002"
    )
    assert _aweme_from_url("https://www.douyin.com/?modal_id=7300000000000000003") == (
        "7300000000000000003"
    )
    assert _aweme_from_url("https://v.douyin.com/abcDEF/") == ""
    assert douyin.DOMAINS[0] == "douyin.com"


def test_extract_douyin_url_from_share_text() -> None:
    share = (
        "4.89 复制打开抖音，看看【示例作者】的作品 "
        "https://v.douyin.com/iRNBho6u/ 复制此链接，打开Dou音搜索"
    )
    assert _extract_douyin_url(share) == "https://v.douyin.com/iRNBho6u/"
    assert _extract_douyin_url(
        "看看 https://www.douyin.com/video/7300000000000000001。"
    ) == "https://www.douyin.com/video/7300000000000000001"
    assert _extract_douyin_url("https://v.douyin.com/iRNBho6u/...") == (
        "https://v.douyin.com/iRNBho6u/"
    )
    assert _extract_douyin_url("https://example.com/a") == ""
    assert _extract_douyin_url("") == ""

    extractor = DouyinExtractor()
    assert extractor.can_handle(share) is True
    assert extractor.can_handle("https://v.douyin.com/iRNBho6u/") is True
    assert extractor.can_handle("https://example.com/a") is False


def test_douyin_preview_prefers_dtk_and_skips_ytdlp(tmp_path: Path) -> None:
    share = (
        "4.89 复制打开抖音，看看【示例作者】的作品 "
        "https://v.douyin.com/iRNBho6u/ 复制此链接"
    )
    pure_url = "https://v.douyin.com/iRNBho6u/"
    settings = _settings(
        tmp_path,
        dtk_api_url="http://127.0.0.1:8000",
        dtk_api_key="dtk-key",
    )
    payload = {
        "data": {
            "aweme_id": "7300000000000000001",
            "caption": "DTK 预览标题",
            "author": {"nickname": "DTK 作者"},
            "duration": 12000,
        }
    }
    client = MagicMock()
    client.get = AsyncMock(
        return_value=httpx.Response(
            200,
            json=payload,
            request=httpx.Request("GET", "http://127.0.0.1:8000/api/v1/douyin/video"),
        )
    )

    result = asyncio.run(
        DouyinExtractor().extract(
            share,
            preview=True,
            free_only=True,
            settings=settings,
            client=client,
        )
    )

    assert result.title == "DTK 预览标题"
    assert result.author == "DTK 作者"
    assert result.duration == 12
    assert result.partial is True
    assert result.coverage == "partial"
    assert result.url == pure_url
    assert client.get.await_args.kwargs["params"]["url"] == pure_url


def _run_dtk_error(status: int, payload: dict[str, object]) -> ClipError:
    url = "http://127.0.0.1:8000/api/hybrid/video_data"
    client = MagicMock()
    client.get = AsyncMock(
        return_value=httpx.Response(
            status, json=payload, request=httpx.Request("GET", url)
        )
    )
    with pytest.raises(ClipError) as exc:
        asyncio.run(
            douyin._call_dtk("http://127.0.0.1:8000", "", "https://v.douyin.com/x/", client)
        )
    return exc.value


def test_douyin_dtk_unauthenticated_error_passthrough() -> None:
    err = _run_dtk_error(401, {"detail": "UNAUTHENTICATED"})

    assert "401 UNAUTHENTICATED" in err.message
    assert "DTK_API_KEY" in err.message
    assert "docs/dtk-setup.md" in err.next_step
    assert err.code == E_DOUYIN_403


def test_douyin_dtk_identity_pool_exhausted_error_passthrough() -> None:
    err = _run_dtk_error(
        400,
        {
            "error": {
                "code": "IDENTITY_POOL_EXHAUSTED",
                "message": "no available identity",
            }
        },
    )

    assert "IDENTITY_POOL_EXHAUSTED" in err.message
    assert "browser profile" in err.message
    assert "docs/dtk-setup.md" in err.next_step
    assert "小号 Cookie" in err.next_step


def test_douyin_dtk_invalid_param_drift_error_passthrough() -> None:
    err = _run_dtk_error(
        400,
        {
            "code": "INVALID_PARAM",
            "message": "UA version drift exceeds tolerance",
        },
    )

    assert "INVALID_PARAM" in err.message
    assert "Chrome/154" in err.message
    assert "UA" in err.next_step
    assert "Chrome/154" in err.next_step
    assert "docs/dtk-setup.md" in err.next_step


def test_douyin_dtk_other_business_error_keeps_status_code_and_redacts() -> None:
    err = _run_dtk_error(
        400,
        {
            "error": {
                "code": "expand_failed",
                "message": "upstream failed Authorization: Bearer sk-secret-123456",
            }
        },
    )

    assert "HTTP 400" in err.message
    assert "expand_failed" in err.message
    assert "sk-secret-123456" not in err.message
    assert "***" in err.message


def test_ua_unified_to_chrome_154() -> None:
    assert "Chrome/154.0.0.0" in xbase.UA
    assert xbase.DEFAULT_HEADERS["User-Agent"] == xbase.UA
    assert douyin.DL_HEADERS["User-Agent"] == xbase.UA


def test_low_info_warnings_bgm_short_normal_and_empty() -> None:
    # 纯 BGM / 低字速的长视频触发告警且不重复
    bgm_warnings = xbase.low_info_warnings("音乐", duration=60)
    assert len(bgm_warnings) == 1
    assert "纯背景音乐" in bgm_warnings[0]

    sparse_warnings = xbase.low_info_warnings("大家好感谢观看点赞关注订阅频道下次见", duration=120)
    assert len(sparse_warnings) == 1

    # 极短视频不误报
    assert xbase.low_info_warnings("三步搞定", duration=12) == []

    # 正常口播不误报
    assert xbase.low_info_warnings("今天我们详细讲解三个提高效率的方法，第一个是先列清单，第二个是分批处理，第三个是及时复盘总结。" * 3, duration=60) == []

    # 空文本 / 纯符号（含未知时长）单条告警不重复
    empty_warnings = xbase.low_info_warnings("♪ ... \n", duration=0)
    assert len(empty_warnings) == 1

    # 未知时长但有文字时不误报
    assert xbase.low_info_warnings("云端语音转录文本", duration=0) == []


def test_douyin_bgm_warning_preserved_on_fetch_and_cache(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path, dtk_api_url="http://127.0.0.1:8000", dtk_api_key="dtk-key"
    )
    payload = {
        "data": {
            "aweme_id": "7300000000000000099",
            "caption": "纯音乐展示",
            "duration": 60000,
            "transcript": "纯音乐",
        }
    }
    client = MagicMock()
    client.get = AsyncMock(
        return_value=httpx.Response(
            200,
            json=payload,
            request=httpx.Request("GET", "http://127.0.0.1:8000/api/v1/douyin/video"),
        )
    )
    url = "https://www.douyin.com/video/7300000000000000099"
    first = asyncio.run(
        DouyinExtractor().extract(
            url, preview=False, free_only=True, settings=settings, client=client
        )
    )
    second = asyncio.run(
        DouyinExtractor().extract(
            url, preview=False, free_only=True, settings=settings, client=client
        )
    )
    assert len(first.warnings) == 1
    assert "纯背景音乐" in first.warnings[0]
    assert second.cached is True
    assert second.warnings == first.warnings
