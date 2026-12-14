"""本地纯文本缓存。

三套 key 并存、互不干扰：
- 按来源标识（`source_key`）缓存已采集原文；
- 按音频文件 SHA-256 缓存转录结果，换标题、换路径都不重复花钱；
- 按来源标识缓存标题、作者等元信息，命中缓存时标题不会退化成占位名。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_key(key: str) -> str:
    """把来源标识压成合法文件名；`bili:BV1xx_p2` 这类分集标识必须保持互不相同。"""
    safe = _UNSAFE_CHARS.sub("_", key.strip()).strip("._")
    if not safe:
        raise ValueError(f"缓存 key 非法: {key!r}")
    return safe


def _read(path: Path) -> str | None:
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip()
    return text or None


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8")
    return path


def read_text_cache(cache_dir: Path, key: str) -> str | None:
    """读取某个来源的缓存正文，未命中返回 None。"""
    return _read(Path(cache_dir) / f"{_safe_key(key)}.txt")


def write_text_cache(cache_dir: Path, key: str, text: str) -> Path:
    """写入缓存正文，返回落盘路径。"""
    return _write(Path(cache_dir) / f"{_safe_key(key)}.txt", text)


def read_meta_cache(cache_dir: Path, key: str) -> dict[str, Any] | None:
    """读取元信息缓存；文件缺失、损坏或不是 JSON 对象时一律返回 None，不抛异常。"""
    path = Path(cache_dir) / f"{_safe_key(key)}.meta.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def write_meta_cache(cache_dir: Path, key: str, meta: dict[str, Any]) -> Path:
    """写入 `{safe_key}.meta.json`，返回落盘路径。"""
    path = Path(cache_dir) / f"{_safe_key(key)}.meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def hash_file_sha256(path: Path) -> str:
    """按分块读取算文件 SHA-256，长视频也不会一次吃满内存。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_audio_cache(cache_dir: Path, digest: str) -> str | None:
    """按音频 SHA-256 读取转录缓存，命中即免掉 ASR 费用。"""
    return _read(Path(cache_dir) / f"audio_{_safe_key(digest)}.txt")


def write_audio_cache(cache_dir: Path, digest: str, text: str) -> Path:
    """按音频 SHA-256 写入转录缓存。"""
    return _write(Path(cache_dir) / f"audio_{_safe_key(digest)}.txt", text)
