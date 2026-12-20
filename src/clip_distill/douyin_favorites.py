"""抖音收藏夹薄封装：只调用 DTK v5 原生收藏夹接口，不做浏览器爬虫。

复用 `.env` 里的 `DTK_API_URL` / `DTK_API_KEY`、本机地址绕代理与统一脱敏逻辑。
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx

from clip_distill.config import Settings, is_local_url, redact_secret
from clip_distill.errors import E_DOUYIN_403, E_NO_MEDIA, ClipError
from clip_distill.extractors.base import DEFAULT_HEADERS
from clip_distill.extractors.douyin import _parse_dtk_error

FAVORITES_PATHS: dict[str, str] = {
    "collections": "/api/v1/douyin/user/collections",
    "bookmarks": "/api/v1/douyin/user/bookmarks",
    "collection": "/api/v1/douyin/collection/posts",
}
FAVORITES_ACTIONS = tuple(FAVORITES_PATHS)
TIMEOUT = 30
DEFAULT_WAIT = 30


def _dtk_root(url: str) -> str:
    """从 DTK_API_URL 推导服务根地址：兼容根地址与完整接口路径两种写法。"""
    base = url.strip().rstrip("/")
    parts = urlsplit(base)
    if "/api/" in parts.path:
        return f"{parts.scheme}://{parts.netloc}"
    return base


async def fetch_favorites(
    action: str,
    settings: Settings,
    *,
    collection_id: str = "",
    identity: str = "",
    extra_params: dict[str, str] | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """调用 DTK v5 收藏夹接口并返回统一信封：`{ok, action, endpoint, data}`。"""
    path = FAVORITES_PATHS.get(action)
    if path is None:
        raise ClipError(
            E_NO_MEDIA,
            f"不支持的收藏夹动作: {action}",
            "可用动作：collections / bookmarks / collection",
        )

    dtk_url = str(getattr(settings, "dtk_api_url", "") or "").strip()
    if not dtk_url:
        raise ClipError(
            E_NO_MEDIA,
            "未配置 DTK_API_URL，无法读取抖音收藏夹",
            "按 docs/dtk-setup.md 启动 DTK v5 自托管服务并导入小号 Cookie 登录态，"
            "把地址和 Key 写入 ~/.config/clip-distill/.env 的 DTK_API_URL / DTK_API_KEY 后重试",
        )
    if action == "collection" and not collection_id:
        raise ClipError(
            E_NO_MEDIA,
            "缺少收藏夹 ID（--id）",
            "先用 collections 动作列出收藏夹 ID，再带 --id 查询单个收藏夹内容",
        )

    endpoint = _dtk_root(dtk_url) + path
    params: dict[str, str] = {}
    if action == "collection":
        params["collection_id"] = collection_id
    effective_identity = (
        identity.strip()
        or str(getattr(settings, "dtk_identity_id", "") or "").strip()
    )
    if effective_identity:
        params["identity"] = effective_identity
    if extra_params:
        params.update({str(key): str(value) for key, value in extra_params.items()})
    params.setdefault("wait", str(DEFAULT_WAIT))
    try:
        wait_seconds = float(params["wait"])
    except (TypeError, ValueError):
        request_timeout: float = TIMEOUT + 15
    else:
        request_timeout = max(TIMEOUT, wait_seconds + 15)

    token = str(getattr(settings, "dtk_api_key", "") or "").strip()
    headers = dict(DEFAULT_HEADERS)
    if token:
        headers["Authorization"] = f"Bearer {token}"

    owns_client = client is None
    http_client = client or httpx.AsyncClient(
        follow_redirects=True,
        trust_env=not is_local_url(endpoint),
        headers=DEFAULT_HEADERS,
    )
    try:
        try:
            resp = await http_client.get(
                endpoint, params=params, headers=headers, timeout=request_timeout
            )
        except httpx.HTTPError as err:
            raise ClipError(
                E_NO_MEDIA,
                f"DTK 收藏夹接口不可用: {redact_secret(str(err))}",
                "确认 DTK 自托管服务已启动（重启电脑后需重新启动），"
                "并按 docs/dtk-setup.md 排障后重试",
            ) from err

        if resp.status_code == 202:
            task_id = ""
            try:
                body = resp.json()
            except ValueError:
                body = None
            if isinstance(body, dict):
                data_node = body.get("data")
                raw_task_id = body.get("task_id") or (
                    data_node.get("task_id") if isinstance(data_node, dict) else ""
                )
                task_id = redact_secret(str(raw_task_id or "").strip())
            task_hint = f"（task_id: {task_id}）" if task_id else ""
            raise ClipError(
                E_NO_MEDIA,
                f"DTK 任务仍在后台执行，未拿到列表（HTTP 202）{task_hint}",
                '可调大等待时间，例如加 --params \'{"wait": 60}\' 或稍后重试',
            )

        if resp.status_code >= 400:
            code, reason = _parse_dtk_error(resp)
            parts = [f"HTTP {resp.status_code}"]
            if code:
                parts.append(code)
            if reason and reason != code:
                parts.append(reason)
            detail = redact_secret(" ".join(parts))
            haystack = f"{code} {reason}".lower()
            if resp.status_code in (401, 403) or "unauthenticated" in haystack:
                if "forbidden_scope" in haystack or (
                    resp.status_code == 403 and effective_identity
                ):
                    next_step = (
                        "使用 `--identity` 查收藏夹需要 Key 同时具备 "
                        "`douyin:read` 和 `identity:manage` 权限；"
                        "请按 docs/dtk-setup.md 重新签发 Key 后重试"
                    )
                else:
                    next_step = (
                        "按 docs/dtk-setup.md 检查管理员是否已初始化、"
                        "DTK_API_KEY 是否有效且具备所需权限后重试"
                    )
                raise ClipError(
                    E_DOUYIN_403,
                    f"DTK 收藏夹接口拒绝访问（{detail}）",
                    next_step,
                )
            raise ClipError(
                E_NO_MEDIA,
                f"DTK 收藏夹接口请求失败（{detail}）",
                "确认 DTK_API_URL 与参数正确（v5.1.4+ 查询本人收藏夹需带 --identity），"
                "并按 docs/dtk-setup.md 排障后重试",
            )

        try:
            payload = resp.json()
        except ValueError as err:
            raise ClipError(
                E_NO_MEDIA,
                f"DTK 收藏夹接口返回的不是合法 JSON（HTTP {resp.status_code}）",
                "确认 DTK_API_URL 指向 DTK v5 自托管服务后重试",
            ) from err
        return {"ok": True, "action": action, "endpoint": path, "data": payload}
    finally:
        if owns_client:
            await http_client.aclose()
