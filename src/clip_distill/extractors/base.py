"""提取器共享契约：协议、yt-dlp 选项、字幕解析、语音转录（本地免费或云端）。

所有平台都只依赖这里，平台之间互不引用，因此不存在循环导入。
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlsplit

import httpx
import yt_dlp

from clip_distill.cache import hash_file_sha256, read_audio_cache, write_audio_cache
from clip_distill.config import Settings, is_local_url
from clip_distill.errors import (
    E_ASR_KEY_MISSING,
    E_COOKIE_INVALID,
    E_COOKIE_LOCKED,
    E_FFMPEG_MISSING,
    E_NO_MEDIA,
    E_PAID_BLOCKED,
    ClipError,
)
from clip_distill.models import LOW_INFO_WARNING, ExtractResult

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
SUB_LANGS = ("ai-zh", "zh-CN", "zh-Hans", "zh", "zh-Hant", "en")

DEFAULT_ASR_BASE = "https://api.siliconflow.cn/v1"
DEFAULT_ASR_MODEL = "FunAudioLLM/SenseVoiceSmall"

# 低信息量 / 纯 BGM 判定阈值：只对 >=30s 音视频检查字数与字速，避免误伤极短视频
LOW_INFO_MIN_DURATION = 30
LOW_INFO_MIN_CHARS = 15
LOW_INFO_MIN_CHARS_PER_SEC = 0.5
_NON_WORD_RE = re.compile(r"[\W_]+")


def low_info_warnings(text: str, duration: int = 0) -> list[str]:
    """检测纯背景音乐或烧录字幕导致的低信息量转录，返回去重的人话提醒列表。"""
    effective_chars = len(_NON_WORD_RE.sub("", text or ""))
    if effective_chars == 0:
        return [LOW_INFO_WARNING]
    try:
        seconds = int(duration or 0)
    except (TypeError, ValueError):
        seconds = 0
    if seconds >= LOW_INFO_MIN_DURATION and (
        effective_chars < LOW_INFO_MIN_CHARS
        or effective_chars / seconds < LOW_INFO_MIN_CHARS_PER_SEC
    ):
        return [LOW_INFO_WARNING]
    return []

# yt-dlp 读浏览器 Cookie 时常见的锁库报错，命中的一律包装成可读提示。
COOKIE_LOCK_HINTS = (
    "could not copy chrome cookie database",
    "cookie database",
    "cookies database",
    "cookie db",
)


@runtime_checkable
class BaseExtractor(Protocol):
    """一个平台一个实现，`can_handle` 必须足够严格，最后兜底交给 WebExtractor。"""

    name: str

    def can_handle(self, target: str) -> bool:
        """判断该提取器能否处理这个目标。"""
        ...

    async def extract(
        self,
        target: str,
        *,
        preview: bool,
        free_only: bool,
        settings: Settings,
        client: httpx.AsyncClient,
    ) -> ExtractResult:
        """抓取并返回统一结果。"""
        ...


def cache_dir(settings: Settings) -> Path:
    return Path(getattr(settings, "cache_dir", None) or "cache")


def build_ydl_opts(settings: Settings, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """组装 yt-dlp 选项。

    Cookie 优先级是硬约定：`cookies.txt` 文件优先，其次才读浏览器；
    文件配了但不存在属于配置错误，必须显式报错而不是悄悄退回浏览器。
    """
    opts: dict[str, Any] = {"quiet": True, "no_warnings": True, "skip_download": True}

    cookie_file = getattr(settings, "ytdlp_cookies_file", None)
    if cookie_file:
        path = Path(cookie_file).expanduser()
        if not path.is_file():
            raise ClipError(
                E_COOKIE_INVALID,
                f"cookies.txt 不存在: {path}",
                "在设置中改填有效的 cookies 文件路径，或清空该项改用 YTDLP_COOKIES_FROM_BROWSER",
            )
        opts["cookiefile"] = str(path)
    elif browser := str(getattr(settings, "ytdlp_cookies_from_browser", "") or "").strip():
        opts["cookiesfrombrowser"] = (browser,)

    if extra:
        opts.update(extra)
    return opts


def _cookie_lock_error(err: BaseException) -> ClipError | None:
    message = str(err).lower()
    if any(hint in message for hint in COOKIE_LOCK_HINTS):
        return ClipError(
            E_COOKIE_LOCKED,
            f"读取浏览器 Cookie 被锁定: {err}",
            "关闭浏览器后重试，或用 --cookies 导出 cookies.txt 并配置到 YTDLP_COOKIES_FILE",
        )
    return None


def _extract_info_sync(target: str, opts: dict[str, Any]) -> dict[str, Any]:
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=False)
    return info or {}


async def extract_info_async(target: str, opts: dict[str, Any]) -> dict[str, Any]:
    """在线程里跑 yt-dlp，并把 Cookie 锁库与解析失败统一翻译成 ClipError。"""
    try:
        return await asyncio.to_thread(_extract_info_sync, target, opts)
    except ClipError:
        raise
    except Exception as err:  # yt-dlp 的 DownloadError 类型不稳定，只能按消息识别
        wrapped = _cookie_lock_error(err)
        if wrapped:
            raise wrapped from err
        raise ClipError(
            E_NO_MEDIA,
            f"视频元信息解析失败: {err}",
            "确认链接可公开访问，或配置 cookies.txt 后重试",
        ) from err


def _download_sync(target: str, opts: dict[str, Any], dest_dir: Path) -> Path:
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([target])
    files = sorted(Path(dest_dir).glob("media.*"))
    if not files:
        raise ClipError(
            E_NO_MEDIA,
            "音轨下载失败，目标目录没有产出文件",
            "确认链接仍可访问，或配置 cookies.txt 后重试",
        )
    return files[0]


async def download_media_async(
    target: str, opts: dict[str, Any], dest_dir: Path
) -> Path:
    """下载最佳音轨到指定目录，返回文件路径。"""
    download_opts = dict(opts)
    download_opts.update(
        {
            "skip_download": False,
            "format": "bestaudio/best",
            "outtmpl": str(Path(dest_dir) / "media.%(ext)s"),
        }
    )
    try:
        return await asyncio.to_thread(_download_sync, target, download_opts, dest_dir)
    except ClipError:
        raise
    except Exception as err:
        wrapped = _cookie_lock_error(err)
        if wrapped:
            raise wrapped from err
        raise ClipError(
            E_NO_MEDIA,
            f"音轨下载失败: {err}",
            "确认链接可访问，或配置 cookies.txt 后重试",
        ) from err


def parse_subtitle_text(raw: str) -> str:
    """把 B站 JSON 字幕或 VTT/SRT 字幕压成逐行纯文本。"""
    raw = raw.strip()
    if raw.startswith("{"):
        data = json.loads(raw)
        if "body" in data:
            return "\n".join(
                str(item.get("content", "")).strip()
                for item in data["body"]
                if item.get("content")
            ).strip()
        if "events" in data:
            lines = [
                "".join(str(seg.get("utf8", "")) for seg in event.get("segs", [])).strip()
                for event in data["events"]
            ]
            return "\n".join(line for line in lines if line).strip()

    lines: list[str] = []
    previous = ""
    for line in raw.splitlines():
        text = re.sub(r"<[^>]+>", "", line).strip()
        if not text or text.startswith(("WEBVTT", "Kind:", "Language:")):
            continue
        if "-->" in text or text.isdigit() or text == previous:
            continue
        lines.append(text)
        previous = text
    return "\n".join(lines).strip()


def pick_subtitle_url(info: dict[str, Any]) -> str | None:
    """优先人工字幕，其次自动字幕，再按中文、英文顺序挑。"""
    for bucket_key in ("subtitles", "automatic_captions"):
        bucket = info.get(bucket_key) or {}
        for lang in SUB_LANGS:
            for fmt in bucket.get(lang) or []:
                if fmt.get("url"):
                    return str(fmt["url"])
    return None


async def transcribe_media_with_meta(
    media_path: Path,
    settings: Settings,
    client: httpx.AsyncClient,
    *,
    free_only: bool,
) -> tuple[str, str]:
    """32kbps / 16kHz / 单声道切分（300s）后并发调用 ASR。

    ASR 地址是本机回环地址时视为本地免费语音识别：不需要 ASR_API_KEY，
    `--free` 放行，独立建 `trust_env=False` 的客户端绕过系统代理，且不计付费服务。
    其他地址按云端 ASR 处理，仍需 Key 与用户授权。

    返回 `(文本, 用掉的付费服务)`：命中音频 SHA-256 缓存或使用本地 ASR 时第二项为空串；
    真正调用云端 ASR 时形如 `asr:api.siliconflow.cn`，供上层如实记账。

    顺序是刻意的：先查音频 SHA-256 缓存，命中就不花一分钱，`--free` 下也照样能用。
    """
    digest = hash_file_sha256(media_path)
    cached = read_audio_cache(cache_dir(settings), digest)
    if cached:
        return cached, ""

    base = str(getattr(settings, "asr_api_base", "") or DEFAULT_ASR_BASE).rstrip("/")
    local_asr = is_local_url(base)
    if free_only and not local_asr:
        raise ClipError(
            E_PAID_BLOCKED,
            "当前为免费模式，已阻止调用云端语音转录",
            "去掉 --free 或配置字幕后重试；也可以把 ASR_API_BASE 指向本机免费语音服务",
        )

    if not shutil.which("ffmpeg"):
        raise ClipError(
            E_FFMPEG_MISSING,
            "未找到 ffmpeg，无法抽取音轨",
            "安装 ffmpeg 并加入 PATH 后重试",
        )

    api_key = str(getattr(settings, "asr_api_key", "") or "").strip()
    if not api_key and not local_asr:
        raise ClipError(
            E_ASR_KEY_MISSING,
            "未配置 ASR_API_KEY，无法执行云端语音转录",
            "在 ~/.config/clip-distill/.env 中填入 ASR_API_KEY，或改用本地免费语音服务 / 带字幕内容",
        )

    paid_service_used = "" if local_asr else f"asr:{urlsplit(base).hostname or base}"
    model = str(getattr(settings, "asr_model", "") or DEFAULT_ASR_MODEL)
    concurrency = max(1, int(getattr(settings, "asr_concurrency", 4) or 4))
    semaphore = asyncio.Semaphore(concurrency)
    # 本机语音服务必须绕开系统代理；云端沿用调用方传入的共享客户端。
    asr_client = (
        httpx.AsyncClient(trust_env=False, follow_redirects=True) if local_asr else client
    )
    owns_client = local_asr

    try:
        with tempfile.TemporaryDirectory(prefix="clip_asr_") as tmp:
            out_template = str(Path(tmp) / "seg_%03d.mp3")
            command = [
                "ffmpeg", "-y", "-i", str(media_path), "-vn",
                "-ac", "1", "-ar", "16000", "-b:a", "32k",
                "-f", "segment", "-segment_time", "300", out_template,
            ]
            result = await asyncio.to_thread(
                subprocess.run, command, capture_output=True, text=True
            )
            if result.returncode != 0:
                raise ClipError(
                    E_NO_MEDIA,
                    f"ffmpeg 抽音切分失败: {result.stderr[-300:]}",
                    "确认文件可被 ffmpeg 解码，或换一条源文件重试",
                )

            segments = sorted(Path(tmp).glob("seg_*.mp3"))
            if not segments:
                raise ClipError(
                    E_NO_MEDIA,
                    "ffmpeg 未产出音频分段",
                    "确认源文件包含音轨后重试",
                )

            auth_headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

            async def transcribe_one(segment: Path) -> str:
                async with semaphore:
                    for attempt in (1, 2):
                        try:
                            response = await asr_client.post(
                                f"{base}/audio/transcriptions",
                                headers=auth_headers,
                                data={"model": model},
                                files={
                                    "file": (
                                        segment.name,
                                        segment.read_bytes(),
                                        "audio/mpeg",
                                    )
                                },
                                timeout=120,
                            )
                            response.raise_for_status()
                            return str(response.json().get("text") or "").strip()
                        except Exception:
                            if attempt == 2:
                                raise
                            await asyncio.sleep(1.5)
                return ""

            try:
                parts = await asyncio.gather(
                    *(transcribe_one(seg) for seg in segments)
                )
            except Exception as err:
                # 可选错误码里没有专门的「ASR 服务异常」，用密钥缺失码承载并给出真实原因。
                if local_asr:
                    raise ClipError(
                        E_ASR_KEY_MISSING,
                        f"本地语音识别调用失败: {err}",
                        "确认本机语音服务已启动（重启电脑后需重新启动），"
                        "并检查 ~/.config/clip-distill/.env 中的 ASR_API_BASE 是否正确",
                    ) from err
                raise ClipError(
                    E_ASR_KEY_MISSING,
                    f"云端语音转录调用失败: {err}",
                    "检查 ASR_API_KEY / ASR_API_BASE 是否有效，或稍后重试",
                ) from err
    finally:
        if owns_client:
            await asr_client.aclose()

    text = "\n".join(part for part in parts if part).strip()
    if text:
        write_audio_cache(cache_dir(settings), digest, text)
    return text, paid_service_used


async def transcribe_media(
    media_path: Path,
    settings: Settings,
    client: httpx.AsyncClient,
    *,
    free_only: bool,
) -> str:
    """M1 兼容入口：只要文本，付费信息由 `transcribe_media_with_meta` 提供。"""
    text, _ = await transcribe_media_with_meta(
        media_path, settings, client, free_only=free_only
    )
    return text
