"""Clip-Distill 阶段 1 统一采集脚本：B站字幕优先 / 公众号与网页 / 本地音视频 32kbps 并发 ASR。"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import trafilatura
import yt_dlp
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / "cache"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
SUB_LANGS = ("ai-zh", "zh-CN", "zh-Hans", "zh", "zh-Hant", "en")
WECHAT_ERRORS = ("环境异常", "该内容已被发布者删除", "此内容因违规无法查看", "访问过于频繁")


def is_bili(target: str) -> bool:
    host = (urlsplit(target).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in ("bilibili.com", "b23.tv"))


def is_wechat(target: str) -> bool:
    host = (urlsplit(target).hostname or "").lower()
    return host == "mp.weixin.qq.com" or host.endswith(".weixin.qq.com")


def cache_path(source_key: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", source_key)
    return CACHE_DIR / f"{safe}.txt"


def read_cache(source_key: str) -> str | None:
    p = cache_path(source_key)
    if p.exists():
        text = p.read_text(encoding="utf-8").strip()
        if text:
            return text
    return None


def write_cache(source_key: str, text: str) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path(source_key).write_text(text.strip() + "\n", encoding="utf-8")


def parse_subtitle_text(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("{"):
        data = json.loads(raw)
        if "body" in data:
            return "\n".join(x.get("content", "").strip() for x in data["body"] if x.get("content")).strip()
        if "events" in data:
            lines = ["".join(s.get("utf8", "") for s in e.get("segs", [])).strip() for e in data["events"]]
            return "\n".join(x for x in lines if x).strip()
    lines, prev = [], ""
    for line in raw.splitlines():
        s = re.sub(r"<[^>]+>", "", line).strip()
        if not s or s.startswith(("WEBVTT", "Kind:", "Language:")) or "-->" in s or s.isdigit():
            continue
        if s != prev:
            lines.append(s)
            prev = s
    return "\n".join(lines).strip()


def pick_subtitle_url(info: dict) -> str | None:
    for bucket in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        for lang in SUB_LANGS:
            for fmt in bucket.get(lang) or []:
                if fmt.get("url"):
                    return fmt["url"]
    return None


def ydl_opts(extra: dict | None = None) -> dict:
    opts: dict = {"quiet": True, "no_warnings": True, "skip_download": True}
    browser = os.getenv("YTDLP_COOKIES_FROM_BROWSER", "").strip()
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    if extra:
        opts.update(extra)
    return opts


async def fetch_bili_comments(client: httpx.AsyncClient, bvid: str) -> list[str]:
    try:
        r = await client.get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}", timeout=8)
        aid = r.json().get("data", {}).get("aid")
        if not aid:
            return []
        r2 = await client.get(
            f"https://api.bilibili.com/x/v2/reply/main?type=1&oid={aid}&mode=3&ps=5", timeout=8
        )
        replies = r2.json().get("data", {}).get("replies") or []
        return [
            f"[赞{c.get('like', 0)}] {(c.get('content') or {}).get('message', '').strip()}"
            for c in replies[:5]
            if (c.get("content") or {}).get("message")
        ]
    except Exception:
        return []


async def transcribe_media(media_path: Path, client: httpx.AsyncClient) -> str:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("未找到 ffmpeg，请先安装并加入 PATH")
    api_key = os.getenv("ASR_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("未配置 ASR_API_KEY，无法执行云端语音转录")
    base = os.getenv("ASR_API_BASE", "https://api.siliconflow.cn/v1").rstrip("/")
    model = os.getenv("ASR_MODEL", "FunAudioLLM/SenseVoiceSmall")
    sem = asyncio.Semaphore(max(1, int(os.getenv("ASR_CONCURRENCY", "4"))))

    with tempfile.TemporaryDirectory(prefix="clip_asr_") as tmp:
        out_tpl = str(Path(tmp) / "seg_%03d.mp3")
        cmd = [
            "ffmpeg", "-y", "-i", str(media_path), "-vn",
            "-ac", "1", "-ar", "16000", "-b:a", "32k",
            "-f", "segment", "-segment_time", "300", out_tpl,
        ]
        res = await asyncio.to_thread(subprocess.run, cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg 抽音切分失败: {res.stderr[-300:]}")
        segs = sorted(Path(tmp).glob("seg_*.mp3"))
        if not segs:
            raise RuntimeError("ffmpeg 未产出音频分段")

        async def asr_one(seg: Path) -> str:
            async with sem:
                for attempt in range(2):
                    try:
                        r = await client.post(
                            f"{base}/audio/transcriptions",
                            headers={"Authorization": f"Bearer {api_key}"},
                            data={"model": model},
                            files={"file": (seg.name, seg.read_bytes(), "audio/mpeg")},
                            timeout=120,
                        )
                        r.raise_for_status()
                        return (r.json().get("text") or "").strip()
                    except Exception:
                        if attempt == 1:
                            raise
                        await asyncio.sleep(1.5)
                return ""

        parts = await asyncio.gather(*(asr_one(s) for s in segs))
        return "\n".join(p for p in parts if p).strip()


async def fetch_bili(url: str, preview: bool, client: httpx.AsyncClient) -> dict:
    def _extract():
        with yt_dlp.YoutubeDL(ydl_opts()) as ydl:
            return ydl.extract_info(url, download=False)

    info = await asyncio.to_thread(_extract)
    bvid = info.get("id") or hashlib.sha1(url.encode()).hexdigest()[:12]
    source_key = f"bili:{bvid}"
    base = {
        "source_key": source_key,
        "platform": "bilibili",
        "title": (info.get("title") or "").strip(),
        "author": (info.get("uploader") or "").strip(),
        "url": info.get("webpage_url") or url,
        "duration": info.get("duration") or 0,
    }
    comments_task = asyncio.create_task(fetch_bili_comments(client, bvid))
    if preview:
        return {
            **base,
            "description": (info.get("description") or "").strip()[:300],
            "top_comments": await comments_task,
        }

    cached = read_cache(source_key)
    if cached:
        return {**base, "text": cached, "top_comments": await comments_task, "cached": True}

    sub_url = pick_subtitle_url(info)
    text = ""
    if sub_url:
        r = await client.get(sub_url, timeout=15)
        r.raise_for_status()
        text = parse_subtitle_text(r.text)

    if not text:
        with tempfile.TemporaryDirectory(prefix="clip_dl_") as tmp:
            dl_opts = ydl_opts({"skip_download": False, "format": "bestaudio/best", "outtmpl": f"{tmp}/audio.%(ext)s"})
            await asyncio.to_thread(lambda: yt_dlp.YoutubeDL(dl_opts).download([url]))
            files = list(Path(tmp).glob("audio.*"))
            if not files:
                raise RuntimeError("B站无字幕且音频下载失败")
            text = await transcribe_media(files[0], client)

    write_cache(source_key, text)
    return {**base, "text": text, "top_comments": await comments_task, "cached": False}


def extract_web_fields(html: str, url: str) -> tuple[str, str, str]:
    wechat = is_wechat(url)
    if wechat and any(err in html for err in WECHAT_ERRORS) and 'id="js_content"' not in html:
        raise RuntimeError("公众号页面受限或已删除")
    meta = trafilatura.extract_metadata(html)
    title = (meta.title or "").strip() if meta else ""
    author = (meta.author or "").strip() if meta else ""
    if wechat:
        if m := re.search(r"var msg_title = '([^']+)'|property=\"og:title\"\s+content=\"([^\"]+)\"", html):
            title = (m.group(1) or m.group(2) or title).strip()
        if m := re.search(r'var nickname = htmlDecode\("([^"]*)"\)|id="js_author"[^>]*>\s*([^<]+)', html):
            author = (m.group(1) or m.group(2) or author).strip()
    text = trafilatura.extract(html, include_tables=True, favor_precision=True) or ""
    if len(text.strip()) < 40:
        text = trafilatura.extract(html, no_fallback=False) or ""
    if len(text.strip()) < 40 and wechat:
        if m := re.search(r'id="js_content"[^>]*>(.*?)</div>\s*<script', html, re.S):
            text = re.sub(r"\n{3,}", "\n\n", re.sub(r"<[^>]+>", "\n", m.group(1))).strip()
    if len(text.strip()) < 20:
        raise RuntimeError("未提取到有效网页正文")
    return title or url[:80], author, text.strip()


async def fetch_web(url: str, preview: bool, client: httpx.AsyncClient) -> dict:
    plat = "wechat" if is_wechat(url) else "web"
    source_key = f"{plat}:{hashlib.sha1(url.strip().encode()).hexdigest()[:12]}"
    if not preview and (cached := read_cache(source_key)):
        return {
            "source_key": source_key, "platform": plat, "title": "", "author": "",
            "url": url, "text": cached, "top_comments": [], "cached": True,
        }
    r = await client.get(url, follow_redirects=True, timeout=20)
    r.raise_for_status()
    title, author, text = extract_web_fields(r.text, str(r.url))
    base = {"source_key": source_key, "platform": plat, "title": title, "author": author, "url": str(r.url)}
    if preview:
        return {**base, "duration": 0, "description": text[:300], "top_comments": []}
    write_cache(source_key, text)
    return {**base, "text": text, "top_comments": [], "cached": False}


async def fetch_local(path: Path, preview: bool, client: httpx.AsyncClient) -> dict:
    st = path.stat()
    sig = hashlib.sha1(f"{path.resolve()}:{st.st_size}:{int(st.st_mtime)}".encode()).hexdigest()[:8]
    source_key = f"local:{path.stem}_{sig}"
    base = {"source_key": source_key, "platform": "local", "title": path.stem, "author": "", "url": str(path.resolve())}
    if preview:
        return {**base, "duration": 0, "description": f"本地文件 ({st.st_size // 1024} KB)", "top_comments": []}
    if cached := read_cache(source_key):
        return {**base, "text": cached, "top_comments": [], "cached": True}
    text = await transcribe_media(path, client)
    write_cache(source_key, text)
    return {**base, "text": text, "top_comments": [], "cached": False}


async def fetch_one(target: str, preview: bool, client: httpx.AsyncClient) -> dict:
    p = Path(target)
    if p.exists() and p.is_file():
        return await fetch_local(p, preview, client)
    if is_bili(target):
        return await fetch_bili(target, preview, client)
    if target.startswith(("http://", "https://")):
        return await fetch_web(target, preview, client)
    raise ValueError(f"不支持的目标（既非本地文件也非 URL）: {target}")


async def main_async(targets: list[str], preview: bool) -> list[dict]:
    sem = asyncio.Semaphore(5)
    async with httpx.AsyncClient(headers=HEADERS) as client:
        async def _run(t: str) -> dict:
            async with sem:
                return await fetch_one(t, preview, client)
        return list(await asyncio.gather(*(_run(t) for t in targets)))


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Clip-Distill 统一内容采集脚本")
    ap.add_argument("targets", nargs="+", help="URL 或本地音视频路径")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help="仅拉取轻量元信息与前 5 条热评")
    mode.add_argument("--full", action="store_true", help="获取完整原文/字幕/ASR 转录（默认）")
    args = ap.parse_args()
    results = asyncio.run(main_async(args.targets, preview=args.preview))
    out = results[0] if len(results) == 1 else results
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
