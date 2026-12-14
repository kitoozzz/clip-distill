"""抖音采集：优先 Douyin_TikTok_Download_API（DTK_API_URL），未配置时降级 yt-dlp。"""
from __future__ import annotations

import asyncio, hashlib, os, sys, tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx, yt_dlp
from dotenv import load_dotenv

from fetch import read_cache, write_cache

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = ("douyin.com", "iesdouyin.com", "v.douyin.com")
# 抖音 CDN 防盗链：不带 UA/Referer 直接 403
DL_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://www.douyin.com/",
}

def is_douyin(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in DOMAINS)

def _url(v) -> str | None:
    if isinstance(v, str): return v if v.startswith("http") else None
    if isinstance(v, list): return next((u for x in v if (u := _url(x))), None)
    if isinstance(v, dict):
        for k in ("video_no_watermark", "no_watermark_url", "play_url", "download_url", "url", "urls", "url_list", "play_addr", "video", "audio"):
            if u := _url(v.get(k)): return u
    return None

def _pick(d: dict, api: bool = False) -> dict:
    d = (d.get("data") or d); d = d.get("result") or d
    a = d.get("author")
    dur = d.get("duration") or d.get("duration_ms") or (d.get("video") or {}).get("duration") or (d.get("media") or {}).get("duration") or 0
    media = next((u for k in ("media", "video", "nwm_video_url", "video_url", "audio") if (u := _url(d.get(k)))), None)
    author = ((a.get("nickname") or a.get("display_name") or a.get("name") or a.get("unique_id")) if isinstance(a, dict) else a) or d.get("uploader") or ""
    return {"id": str(d.get("aweme_id") or d.get("id") or ""), "title": (d.get("caption") or d.get("desc") or d.get("title") or "").strip(),
            "author": str(author).strip(), "duration": round(dur / 1000) if api and dur > 1000 else int(dur),
            "media": media, "text": (d.get("transcript") or d.get("subtitle") or "").strip()}

def _ytdlp(url: str, tmp: str | None = None) -> tuple[dict, Path | None]:
    opts = {"quiet": True, "no_warnings": True, "skip_download": tmp is None}
    if tmp: opts |= {"format": "bestaudio/best", "outtmpl": f"{tmp}/audio.%(ext)s"}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=tmp is not None)
    except Exception as err:
        raise RuntimeError(f"yt-dlp 解析抖音失败，建议配置 DTK_API_URL（Douyin_TikTok_Download_API）: {err}") from err
    files = sorted(Path(tmp).glob("audio.*")) if tmp else []
    return _pick(info), (files[0] if files else None)

async def fetch_douyin(url: str, preview: bool, client: httpx.AsyncClient, transcribe_fn=None) -> dict:
    load_dotenv(ROOT / ".env")
    api, token = os.getenv("DTK_API_URL", "").strip().rstrip("/"), os.getenv("DTK_API_KEY", "").strip()
    with tempfile.TemporaryDirectory(prefix="clip_douyin_") as tmp:
        if api:
            has_path = bool(urlsplit(api).path.strip("/"))
            endpoint = api if has_path else f"{api}{'/api/v1/douyin/video' if token else '/api/hybrid/video_data'}"
            params = {"url": url, "minimal": "false"} if "/api/hybrid/" in endpoint else {"url": url, "wait": "15"}
            headers = {"Authorization": f"Bearer {token}"} if token else None
            r = await client.get(endpoint, params=params, headers=headers, timeout=30)
            r.raise_for_status()
            info, media = _pick(r.json(), True), None
            if not (info["text"] or info["media"]):  # DTK 偶发返回空媒体 → 用 yt-dlp 兜底
                try:
                    info, media = await asyncio.to_thread(_ytdlp, url, None if preview else tmp)
                except Exception as err:
                    print(f"[warn] DTK 无媒体且 yt-dlp 兜底失败：{err}", file=sys.stderr)
        else:
            info, media = await asyncio.to_thread(_ytdlp, url, None if preview else tmp)
        key = f"douyin:{info['id'] or hashlib.sha1(url.encode()).hexdigest()[:12]}"
        base = {"source_key": key, "platform": "douyin", "title": info["title"],
                "author": info["author"], "url": url, "duration": info["duration"]}
        if preview:
            return {**base, "description": info["title"][:300]}
        if cached := read_cache(key): return {**base, "text": cached, "cached": True}
        if not info["text"] and transcribe_fn:
            if info["media"]:
                r = await client.get(info["media"], headers=DL_HEADERS, follow_redirects=True, timeout=180)
                r.raise_for_status()
                media = Path(tmp) / "audio.mp4"
                media.write_bytes(r.content)
            info["text"] = await transcribe_fn(media, client) if media else ""
        if not info["text"]: raise RuntimeError("抖音获取失败：请配置 DTK_API_URL（Douyin_TikTok_Download_API）或提供可用的转写服务")
        write_cache(key, info["text"])
        return {**base, "text": info["text"], "cached": False}
