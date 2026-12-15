"""可选插件：按 `custom-source-key` 查重后写入思源，重复来源不重复建文档。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from clip_distill.config import Settings, is_local_url
from clip_distill.errors import E_SIYUAN_OFFLINE, ClipError

from .markdown import sanitize_title, split_front_matter

SOURCE_KEY_ATTR = "custom-source-key"
DEFAULT_BASE_URL = "http://127.0.0.1:6806"

# 进程内幂等缓存：思源 SQL 索引有几秒延迟，同一次批处理里刚建好的文档还查不到，
# 靠内存里的已推集合挡住重复建文。只活在当前进程，重启后重新以思源为准。
_SESSION_PUSHED_KEYS: set[str] = set()

__all__ = ["SOURCE_KEY_ATTR", "push_markdown", "reset_session_cache"]


def reset_session_cache() -> None:
    """清空进程内幂等缓存，测试或长驻进程需要重新核对思源时调用。"""
    _SESSION_PUSHED_KEYS.clear()


def _call(
    client: httpx.Client, base: str, token: str, path: str, payload: dict[str, Any]
) -> Any:
    response = client.post(
        base + path, json=payload, headers={"Authorization": f"Token {token}"}
    )
    response.raise_for_status()
    data = response.json()
    if data.get("code") != 0:
        raise RuntimeError(f"思源接口 {path} 失败: code={data.get('code')} msg={data.get('msg')}")
    return data.get("data")


def push_markdown(md_path: Path, settings: Settings, sub_dir: str = "") -> str:
    """推送一篇 Markdown；同一 source_key 已存在时返回 "skipped"。"""
    md_path = Path(md_path)
    meta, body = split_front_matter(md_path.read_text(encoding="utf-8"))
    source_key = str(meta.get("source_key") or "").strip()
    if not source_key:
        raise ValueError(f"Markdown 顶部 YAML 缺少 source_key: {md_path}")
    if source_key in _SESSION_PUSHED_KEYS:
        return "skipped"

    base = str(getattr(settings, "siyuan_api_url", "") or DEFAULT_BASE_URL).rstrip("/")
    token = str(getattr(settings, "siyuan_token", "") or "").strip()
    notebook = str(getattr(settings, "siyuan_notebook_id", "") or "").strip()
    if not token or not notebook:
        raise ClipError(
            E_SIYUAN_OFFLINE,
            "未配置 SIYUAN_TOKEN / SIYUAN_NOTEBOOK_ID",
            "在 .env 中补齐思源配置后重试；本地 Markdown 已安全保存",
            saved_artifacts=[str(md_path)],
        )

    title = sanitize_title(str(meta.get("title") or md_path.stem))
    statement = (
        "SELECT root_id FROM attributes WHERE name='{}' AND value='{}' LIMIT 1".format(
            SOURCE_KEY_ATTR, source_key.replace("'", "''")
        )
    )
    doc_path = "/" + "/".join(part for part in (sub_dir.strip().strip("/"), title) if part)

    try:
        with httpx.Client(timeout=30, trust_env=not is_local_url(base)) as client:
            existing = _call(
                client, base, token, "/api/query/sql", {"stmt": statement}
            ) or []
            if existing:
                return "skipped"
            doc_id = _call(
                client,
                base,
                token,
                "/api/filetree/createDocWithMd",
                {"notebook": notebook, "path": doc_path, "markdown": body},
            )
            _call(
                client,
                base,
                token,
                "/api/attr/setBlockAttrs",
                {"id": doc_id, "attrs": {SOURCE_KEY_ATTR: source_key}},
            )
    except Exception as err:
        raise ClipError(
            E_SIYUAN_OFFLINE,
            f"写入思源失败: {err}",
            "确认思源已启动且 token/笔记本 ID 有效后重试；本地 Markdown 已安全保存",
            saved_artifacts=[str(md_path)],
        ) from err
    _SESSION_PUSHED_KEYS.add(source_key)
    return str(doc_id)
