"""抖音采集：优先 Douyin_TikTok_Download_API（DTK_API_URL），未配置时降级 yt-dlp。"""
from __future__ import annotations

import asyncio, hashlib, os, tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx, yt_dlp
from dotenv import load_dotenv

from fetch import read_cache, write_cache

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = ("douyin.com", "iesdouyin.com", "v.douyin.com")

def is_douyin(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in DOMAINS)

def _pick(d: dict, api: bool = False) -> dict:
    d = d.get("data") or d
    d = d.get("result") or d
    a, dur = d.get("author"), d.get("duration") or 0
    plays = ((d.get("video") or {}).get("play_addr") or {}).get("url_list") or []
    media = plays[0] if plays else (d.get("nwm_video_url") or d.get("video_url"))
    return {"id": str(d.get("aweme_id") or d.get("id") or ""), "title": (d.get("desc") or d.get("title") or "").strip(),
            "author": ((a.get("nickname") if isinstance(a, dict) else a) or d.get("uploader") or "").strip(),
            "duration": round(dur / 1000) if api and dur > 1000 else int(dur),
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
            endpoint = api if has_path else f"{api}{'/api/v1/platforms/douyin/parse' if token else '/api/hybrid/video_data'}"
            params = {"url": url, "minimal": "false"} if "/api/hybrid/" in endpoint else {"url": url, "wait": "15"}
            headers = {"Authorization": f"Bearer {token}"} if token else None
            r = await client.get(endpoint, params=params, headers=headers, timeout=30)
            r.raise_for_status()
            info, media = _pick(r.json(), True), None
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
                r = await client.get(info["media"], follow_redirects=True, timeout=120)
                r.raise_for_status()
                media = Path(tmp) / "audio.mp4"
                media.write_bytes(r.content)
            info["text"] = await transcribe_fn(media, client) if media else ""
        if not info["text"]: raise RuntimeError("抖音获取失败：请配置 DTK_API_URL（Douyin_TikTok_Download_API）或提供可用的转写服务")
        write_cache(key, info["text"])
        return {**base, "text": info["text"], "cached": False}
