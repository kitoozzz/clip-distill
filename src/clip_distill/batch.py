"""批量处理：分步断点续跑 + 按平台独立限流熔断。

三条硬约束：
- 已落盘的成果绝不重做：state.jsonl 里 done 且文件还在就跳过，只补缺失步骤。
- 风控熔断按平台隔离：一个平台被限流，其他平台照常跑完。
- 默认免费：free_only=True、distill=False，调用方显式授权才会花钱。
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from clip_distill.config import Settings, redact_secret
from clip_distill.distill import distill_markdown
from clip_distill.errors import E_DOUYIN_403, E_WECHAT_BLOCKED, ClipError
from clip_distill.extractors import extract_one
from clip_distill.sinks.markdown import save_raw_markdown
from clip_distill.sinks.siyuan import push_markdown

ItemStatus = Literal["done", "skipped", "failed", "paused"]

STEP_KEYS = ("extract", "save", "distill", "push")
STEP_VALUES = ("ok", "skipped", "failed", "pending")
ITEM_STATUSES = ("done", "skipped", "failed", "paused")

STATE_FILE_NAME = "state.jsonl"
E_PLATFORM_PAUSED = "E_PLATFORM_PAUSED"
E_SAVE_FAILED = "E_SAVE_FAILED"
E_DISTILL_FAILED = "E_DISTILL_FAILED"
E_BATCH_FAILED = "E_BATCH_FAILED"

DEFAULT_CONCURRENCY = 4
DEFAULT_CIRCUIT_BREAKER_THRESHOLD = 3

# 风控/限流失败的判定口径：标准错误码优先，其次按消息里的状态码兜底。
RATE_LIMIT_CODES = (E_DOUYIN_403, E_WECHAT_BLOCKED)
RATE_LIMIT_HINTS = (
    "429",
    "403",
    "too many requests",
    "rate limit",
    "forbidden",
)

_DOUYIN_SUFFIXES = ("douyin.com", "iesdouyin.com")
_BILIBILI_SUFFIXES = ("bilibili.com", "b23.tv")
_WECHAT_SUFFIXES = ("mp.weixin.qq.com",)

STATUS_LABELS = {
    "done": "完成",
    "skipped": "跳过",
    "failed": "失败",
    "paused": "暂停",
}


# ---------------------------------------------------------------- 读取输入


def load_urls_file(path: Path) -> list[str]:
    """读 URL 清单：兼容 UTF-8 / UTF-8-SIG，忽略空行与注释行，保序去重。"""
    raw = Path(path).expanduser().read_text(encoding="utf-8-sig")
    return _dedupe(
        line.strip()
        for line in raw.splitlines()
        if line.strip() and not line.strip().startswith("#")
    )


def _dedupe(values: Iterable[str]) -> list[str]:
    """保序去重：同批重复目标只处理一次。"""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def detect_platform(target: str) -> str:
    """按域名归平台：douyin / bilibili / wechat / web / local。"""
    text = (target or "").strip()
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https"):
        return "local"
    host = (parts.hostname or "").lower()
    if host.endswith(_DOUYIN_SUFFIXES):
        return "douyin"
    if host.endswith(_BILIBILI_SUFFIXES):
        return "bilibili"
    if host.endswith(_WECHAT_SUFFIXES):
        return "wechat"
    return "web"


# ---------------------------------------------------------------- 状态文件


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _new_steps() -> dict[str, str]:
    """四个步骤全量占位，读状态的人不用猜缺了哪一步。"""
    return {key: "pending" for key in STEP_KEYS}


def _prior_steps(prior: dict[str, Any]) -> dict[str, str]:
    """把上一条记录里的分步进度规整成完整四步，脏值一律退回 pending。"""
    raw = prior.get("steps")
    steps = _new_steps()
    if not isinstance(raw, dict):
        return steps
    for key in STEP_KEYS:
        value = str(raw.get(key) or "pending")
        steps[key] = value if value in STEP_VALUES else "pending"
    return steps


def read_state_history(state_file: Path) -> dict[str, dict[str, Any]]:
    """读 `state.jsonl`：同一 target 以最后一行为准，坏行跳过不炸整批。"""
    latest: dict[str, dict[str, Any]] = {}
    path = Path(state_file).expanduser()
    if not path.is_file():
        return latest
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            record = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and record.get("target"):
            latest[str(record["target"])] = record
    return latest


class _StateRecorder:
    """追加写状态文件；加锁保证并发任务不会把两行 JSON 写串。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = asyncio.Lock()

    async def append(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, default=str)
        async with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")


# ---------------------------------------------------------------- 熔断计数


def _is_rate_limited(code: str, message: str) -> bool:
    """风控/限流判定：标准错误码命中，或消息里出现 429/403 之类的字样。"""
    if code in RATE_LIMIT_CODES:
        return True
    lowered = message.lower()
    return any(hint in lowered for hint in RATE_LIMIT_HINTS)


def _register_failure(
    platform: str,
    code: str,
    message: str,
    breaker: dict[str, int],
    paused_platforms: list[str],
    threshold: int,
) -> None:
    """连续风控失败累加；达到阈值只把本平台标成暂停。"""
    if not _is_rate_limited(code, message):
        return
    count = breaker.get(platform, 0) + 1
    breaker[platform] = count
    if count >= threshold and platform not in paused_platforms:
        paused_platforms.append(platform)


def _reset_breaker(platform: str, breaker: dict[str, int]) -> None:
    """同平台任意一条成功就清零，避免偶发失败拖垮整批。"""
    breaker[platform] = 0


def _merge_paid(current: str, extra: str) -> str:
    """把采集与提炼各自用掉的付费服务合并成去重后的逗号列表。"""
    value = str(extra or "").strip()
    if not value:
        return current
    parts = [part for part in current.split(",") if part] if current else []
    if value not in parts:
        parts.append(value)
    return ",".join(parts)


def _error_parts(err: BaseException) -> tuple[str, str]:
    """异常统一成（错误码, 脱敏原因），非标准异常也有落点。"""
    if isinstance(err, ClipError):
        return err.code, redact_secret(err.message)
    return E_BATCH_FAILED, redact_secret(f"{type(err).__name__}: {err}")


# ---------------------------------------------------------------- 单条处理


@dataclass
class _BatchConfig:
    output_dir: Path
    settings: Settings
    concurrency: int
    free_only: bool
    distill: bool
    template_name: str
    on_overflow: str
    push_dir: str
    retry_failed_only: bool
    threshold: int


async def _process_target(
    target: str,
    prior: dict[str, Any],
    platform: str,
    cfg: _BatchConfig,
    breaker: dict[str, int],
    paused_platforms: list[str],
    sem: asyncio.Semaphore,
) -> dict[str, Any]:
    """跑一条目标；能复用旧成果的步骤一律不重做。"""
    prior_steps = _prior_steps(prior)
    saved_path = str(prior.get("saved_path") or "")
    local_exists = bool(saved_path) and Path(saved_path).expanduser().is_file()
    reused_local = local_exists
    paid_service = str(prior.get("paid_service_used") or "") if local_exists else ""

    def make(
        status: ItemStatus,
        *,
        steps: dict[str, str],
        saved: str = "",
        code: str = "",
        message: str = "",
        paid: str = "",
    ) -> dict[str, Any]:
        return {
            "target": target,
            "platform": platform,
            "status": status,
            "steps": {key: steps.get(key, "pending") for key in STEP_KEYS},
            "saved_path": saved,
            "error_code": code,
            "error": redact_secret(message),
            "paid_service_used": paid,
            "updated_at": _now_iso(),
        }

    if cfg.retry_failed_only and prior.get("status") not in ("failed", "paused"):
        return make(
            "skipped",
            steps=prior_steps,
            saved=saved_path if local_exists else "",
            message="上次不是失败或暂停状态，不在 --retry-failed 的重跑范围内",
            paid=paid_service,
        )

    if prior.get("status") == "done" and local_exists:
        return make(
            "skipped",
            steps=prior_steps,
            saved=saved_path,
            message="上次已完成且本地文件仍在，自动跳过",
            paid=paid_service,
        )

    if platform in paused_platforms:
        return make(
            "paused",
            steps=prior_steps,
            saved=saved_path if local_exists else "",
            code=E_PLATFORM_PAUSED,
            message=(
                f"{platform} 平台连续触发风控/限流，已熔断暂停，"
                "本次不再执行同平台条目；其他平台不受影响"
            ),
            paid=paid_service,
        )

    steps = _new_steps()

    if local_exists:
        # 上次已经落盘：只补缺失步骤，不重新抓网页、不重新转录音频。
        steps["extract"] = "skipped"
        steps["save"] = "skipped"
    else:
        try:
            async with sem:
                result = await extract_one(
                    target,
                    preview=False,
                    free_only=cfg.free_only,
                    settings=cfg.settings,
                )
        # 采集层异常类型不稳定（网络/解析/第三方库），统一降级为单条失败。
        except Exception as err:  # noqa: BLE001
            code, message = _error_parts(err)
            steps["extract"] = "failed"
            _register_failure(
                platform, code, message, breaker, paused_platforms, cfg.threshold
            )
            return make("failed", steps=steps, code=code, message=message)

        steps["extract"] = "ok"
        _reset_breaker(platform, breaker)
        paid_service = _merge_paid(
            paid_service, str(getattr(result, "paid_service_used", "") or "")
        )

        try:
            saved_path = str(save_raw_markdown(result, cfg.output_dir))
        except (OSError, ValueError) as err:
            steps["save"] = "failed"
            return make(
                "failed",
                steps=steps,
                code=E_SAVE_FAILED,
                message=f"写入本地 Markdown 失败: {err}",
            )
        steps["save"] = "ok"

    if not cfg.distill or (reused_local and prior_steps.get("distill") == "ok"):
        steps["distill"] = "skipped"
    else:
        try:
            async with sem:
                outcome = await distill_markdown(
                    Path(saved_path),
                    cfg.settings,
                    template_name=cfg.template_name,
                    on_overflow=cfg.on_overflow,
                    free_only=cfg.free_only,
                )
        # 提炼层异常类型不稳定，统一降级为单条失败，原文已保留。
        except Exception as err:  # noqa: BLE001
            code, message = _error_parts(err)
            steps["distill"] = "failed"
            return make(
                "failed", steps=steps, saved=saved_path, code=code, message=message,
                paid=paid_service,
            )

        if not bool(outcome.get("ok", True)):
            steps["distill"] = "failed"
            return make(
                "failed",
                steps=steps,
                saved=saved_path,
                code=str(outcome.get("error_code") or E_DISTILL_FAILED),
                message=str(outcome.get("error") or "提炼未成功，原文已保留"),
                paid=paid_service,
            )
        steps["distill"] = "ok"
        saved_path = str(outcome.get("saved_path") or saved_path)
        paid_service = _merge_paid(
            paid_service, str(outcome.get("paid_service_used") or "")
        )

    token = str(getattr(cfg.settings, "siyuan_token", "") or "").strip()
    if (
        not cfg.push_dir.strip()
        or not token
        or (reused_local and prior_steps.get("push") == "ok")
    ):
        steps["push"] = "skipped"
    else:
        try:
            pushed = await asyncio.to_thread(
                push_markdown, Path(saved_path), cfg.settings, cfg.push_dir
            )
        # 推送层异常类型不稳定，本地文件已安全保存，只标记推送失败。
        except Exception as err:  # noqa: BLE001
            code, message = _error_parts(err)
            steps["push"] = "failed"
            return make(
                "failed", steps=steps, saved=saved_path, code=code, message=message,
                paid=paid_service,
            )
        steps["push"] = "skipped" if str(pushed) == "skipped" else "ok"

    return make("done", steps=steps, saved=saved_path, paid=paid_service)


async def _run_all(
    targets: list[str],
    prior_map: dict[str, dict[str, Any]],
    cfg: _BatchConfig,
    state_path: Path,
) -> tuple[list[dict[str, Any]], list[str]]:
    """平台内串行、平台间并发：熔断计数才有确定的“连续”含义。"""
    recorder = _StateRecorder(state_path)
    breaker: dict[str, int] = {}
    paused_platforms: list[str] = []
    sem = asyncio.Semaphore(max(1, int(cfg.concurrency)))

    groups: dict[str, list[tuple[int, str]]] = {}
    for index, target in enumerate(targets):
        groups.setdefault(detect_platform(target), []).append((index, target))

    async def run_platform(
        platform: str, entries: list[tuple[int, str]]
    ) -> list[tuple[int, dict[str, Any]]]:
        collected: list[tuple[int, dict[str, Any]]] = []
        for index, target in entries:
            record = await _process_target(
                target,
                prior_map.get(target, {}),
                platform,
                cfg,
                breaker,
                paused_platforms,
                sem,
            )
            collected.append((index, record))
            await recorder.append(record)
        return collected

    batches = await asyncio.gather(
        *(run_platform(platform, entries) for platform, entries in groups.items())
    )

    items: list[dict[str, Any] | None] = [None] * len(targets)
    for batch in batches:
        for index, record in batch:
            items[index] = record
    return [item for item in items if item is not None], sorted(paused_platforms)


# ---------------------------------------------------------------- 对外入口


def run_batch(
    urls_file: Path | None = None,
    *,
    targets: list[str] | None = None,
    output_dir: Path | None = None,
    state_file: Path | None = None,
    settings: Settings | None = None,
    concurrency: int = DEFAULT_CONCURRENCY,
    free_only: bool = True,
    distill: bool = False,
    template_name: str = "article",
    on_overflow: str = "error",
    push_dir: str = "",
    retry_failed_only: bool = False,
    circuit_breaker_threshold: int = DEFAULT_CIRCUIT_BREAKER_THRESHOLD,
) -> dict[str, Any]:
    """跑一整批目标，返回结构化汇总；默认安全免费（不提炼、不花付费额度）。

    同步入口：内部用 `asyncio.run` 驱动并发，不要在已运行的事件循环里直接调用。
    """
    resolved = settings if settings is not None else Settings()
    out_dir = (
        Path(output_dir).expanduser()
        if output_dir is not None
        else Path(resolved.output_dir).expanduser()
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = (
        Path(state_file).expanduser()
        if state_file is not None
        else out_dir / STATE_FILE_NAME
    )

    if targets is not None:
        urls = _dedupe(targets)
    elif urls_file is not None:
        urls = load_urls_file(Path(urls_file))
    else:
        raise ValueError("未提供批量目标：urls_file 与 targets 至少给一个")

    cfg = _BatchConfig(
        output_dir=out_dir,
        settings=resolved,
        concurrency=max(1, int(concurrency)),
        free_only=bool(free_only),
        distill=bool(distill),
        template_name=str(template_name),
        on_overflow=str(on_overflow),
        push_dir=str(push_dir or ""),
        retry_failed_only=bool(retry_failed_only),
        threshold=max(1, int(circuit_breaker_threshold)),
    )

    prior_map = read_state_history(state_path)
    items, paused_platforms = asyncio.run(_run_all(urls, prior_map, cfg, state_path))

    counts = {status: 0 for status in ITEM_STATUSES}
    for item in items:
        counts[item["status"]] += 1

    return {
        "ok": counts["failed"] == 0,
        "total": len(items),
        "counts": counts,
        "paused_platforms": paused_platforms,
        "state_file": str(state_path),
        "items": items,
    }


# ---------------------------------------------------------------- 人读报告


def write_batch_report(summary: dict[str, Any], report_path: Path) -> Path:
    """写 `report.md`：总览、暂停平台、成功清单、失败清单与可直接复制的重试命令。"""
    path = Path(report_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)

    items = [item for item in (summary.get("items") or []) if isinstance(item, dict)]
    raw_counts = summary.get("counts")
    counts = raw_counts if isinstance(raw_counts, dict) else {}
    paused_platforms = [str(name) for name in (summary.get("paused_platforms") or [])]

    lines: list[str] = ["# clip-distill 批量处理报告", ""]
    lines.append(f"- 生成时间：{_now_iso()}")
    if summary.get("state_file"):
        lines.append(f"- 断点状态文件：{summary['state_file']}")
    lines.append(f"- 目标总数：{int(summary.get('total') or len(items))}")
    lines.append("")

    lines.extend(["## 总览", "", "| 结果 | 数量 |", "| --- | --- |"])
    for status in ITEM_STATUSES:
        lines.append(f"| {STATUS_LABELS[status]} | {int(counts.get(status) or 0)} |")
    lines.append("")

    if paused_platforms:
        lines.extend(["## 已暂停平台", ""])
        for name in paused_platforms:
            lines.append(
                f"- {name}：连续触发风控/限流，已熔断暂停；同批其他平台不受影响。"
            )
        lines.extend(["", "处理建议：稍后单独重试这些平台，或更换网络/补齐 Cookie。", ""])

    succeeded = [
        item for item in items if item.get("status") in ("done", "skipped")
    ]
    lines.extend(["## 成功清单", ""])
    if succeeded:
        for item in succeeded:
            label = STATUS_LABELS.get(str(item.get("status")), "完成")
            lines.append(f"- {item.get('target')}（{label}）")
            saved = str(item.get("saved_path") or "")
            if saved:
                lines.append(f"  - 保存路径：{saved}")
    else:
        lines.append("本次没有成功条目。")
    lines.append("")

    problems = [item for item in items if item.get("status") in ("failed", "paused")]
    lines.extend(["## 失败与暂停清单", ""])
    if problems:
        for item in problems:
            code = str(item.get("error_code") or "-")
            reason = redact_secret(str(item.get("error") or "未提供原因"))
            lines.append(f"- [{code}] {item.get('target')}")
            lines.append(f"  - 平台：{item.get('platform') or '未知'}")
            lines.append(f"  - 原因：{reason}")
            saved = str(item.get("saved_path") or "")
            if saved:
                lines.append(f"  - 已保住：{saved}")
        lines.extend(
            [
                "",
                "重试命令（直接复制执行，只重跑失败或暂停的条目）：",
                "",
                "```bash",
                "clip-distill batch <urls_file> --retry-failed",
                "```",
            ]
        )
    else:
        lines.append("无失败或暂停条目。")
    lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")
    return path
