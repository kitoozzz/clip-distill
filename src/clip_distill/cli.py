"""clip-distill 命令行入口：doctor / fetch / push / estimate / distill / batch / douyin-favorites。

默认输出给人看，--json 输出机器可读结构，供任何 AI Agent 直接解析。
"""
from __future__ import annotations

import argparse
import asyncio
import copy as _copy
import dataclasses
import inspect
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from clip_distill.config import Settings, load_settings
from clip_distill.distill import (
    DEFAULT_MAX_CHARS,
    distill_markdown,
    estimate_targets,
)
from clip_distill.doctor import format_doctor_report, run_doctor
from clip_distill.douyin_favorites import FAVORITES_ACTIONS, fetch_favorites
from clip_distill.errors import E_PAID_BLOCKED, ClipError
from clip_distill.extractors import extract_one
from clip_distill.models import ExtractResult
from clip_distill.sinks.markdown import (
    build_prompt_bundle,
    save_raw_markdown,
    validate_note,
)
from clip_distill.sinks.siyuan import push_markdown

try:  # batch 由 M3-A 提供；并行开发期间缺失也不能拖垮其余子命令
    from clip_distill.batch import load_urls_file, run_batch, write_batch_report
except ImportError:  # pragma: no cover
    load_urls_file = run_batch = write_batch_report = None  # type: ignore[assignment]

PAID_SETTING_FIELDS = ("asr_api_key", "llm_api_key")
TEMPLATES = ("tutorial", "analysis", "article")
OVERFLOW_CHOICES = ("error", "save-raw", "chunk")
FETCH_CONCURRENCY = 4

# batch 汇总的四档去向，顺序即人类输出的打印顺序
BATCH_COUNTS = (
    ("done", "完成"),
    ("skipped", "跳过"),
    ("failed", "失败"),
    ("paused", "暂停"),
)
# 熔断平台字段兼容多种命名
TRIPPED_PLATFORM_KEYS = ("paused_platforms", "tripped_platforms", "broken_platforms")

# estimate 的四档去向，顺序即人类输出的打印顺序，与 distill 的汇总字段同名
ESTIMATE_BUCKETS = (
    ("cached_free", "已有缓存（免费）"),
    ("free_direct", "可直接抓取（免费）"),
    ("may_need_paid", "可能需付费转录"),
    ("unknown", "无法识别"),
)


def _configure_stdout() -> None:
    """Windows 控制台默认不是 UTF-8，中文输出会花屏。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def _as_dict(result: ExtractResult | Mapping[str, Any] | Any) -> dict[str, Any]:
    """把采集结果统一成 dict：兼容 dict / dataclass / pydantic。"""
    if isinstance(result, Mapping):
        return dict(result)
    for attr in ("to_dict", "model_dump", "dict"):
        method = getattr(result, attr, None)
        if callable(method):
            try:
                return dict(method())
            except (TypeError, ValueError, AttributeError):
                continue
    if dataclasses.is_dataclass(result) and not isinstance(result, type):
        return dataclasses.asdict(result)
    return {"raw": str(result)}


def _free_settings(settings: Settings) -> Settings:
    """--free 硬闸：把付费密钥清空后再往采集层传，下游物理上无法调用 ASR/LLM。"""
    fields = {name: "" for name in PAID_SETTING_FIELDS if hasattr(settings, name)}
    if not fields:
        return settings
    if dataclasses.is_dataclass(settings) and not isinstance(settings, type):
        return dataclasses.replace(settings, **fields)
    model_copy = getattr(settings, "model_copy", None)
    if callable(model_copy):
        return model_copy(update=fields)
    clone = _copy.copy(settings)
    for name, value in fields.items():
        setattr(clone, name, value)
    return clone


def _resolve_output_dir(settings: Settings, raw_out: str | None) -> Path:
    if raw_out:
        return Path(raw_out).expanduser()
    configured = getattr(settings, "output_dir", None) or "./notes"
    return Path(configured).expanduser()


async def _fetch_target(
    target: str,
    settings: Settings,
    preview: bool,
    free_only: bool,
    sem: asyncio.Semaphore,
) -> tuple[str, Any, dict[str, Any]]:
    async with sem:
        outcome = await extract_one(
            target,
            settings=settings,
            preview=preview,
            free_only=free_only,
        )
        data = _as_dict(outcome)
    data.setdefault("target", target)
    return target, outcome, data


async def _fetch_all(
    targets: list[str], settings: Settings, preview: bool, free_only: bool
) -> list[tuple[str, Any, dict[str, Any]]]:
    sem = asyncio.Semaphore(FETCH_CONCURRENCY)
    return list(
        await asyncio.gather(
            *(_fetch_target(t, settings, preview, free_only, sem) for t in targets)
        )
    )


def _report_error(err: ClipError, as_json: bool) -> int:
    if as_json:
        print(json.dumps(err.to_dict(), ensure_ascii=False, indent=2, default=str))
    else:
        print(err.format_human(), file=sys.stderr)
    return 1


def _print_fetch_human(items: list[dict[str, Any]]) -> None:
    print(f"共 {len(items)} 条结果")
    for index, item in enumerate(items, 1):
        title = item.get("title") or item.get("url") or item.get("target") or "(无标题)"
        author = item.get("author") or ""
        print()
        print(f"[{index}] {title}" + (f" - {author}" if author else ""))
        for key, label in (("platform", "来源"), ("url", "链接"), ("saved_path", "已保存")):
            if item.get(key):
                print(f"    {label}: {item[key]}")
        if item.get("cached"):
            print("    命中缓存: 是")
        if item.get("paid_service_used"):
            print(f"    付费服务: {item['paid_service_used']}")
        if item.get("missing_reason"):
            print(f"    覆盖说明: {item['missing_reason']}")
        for warning in item.get("warnings") or []:
            print(f"    提醒: {warning}")
        body = str(item.get("text") or item.get("description") or "")
        if body:
            preview = body if len(body) <= 300 else body[:300] + " ..."
            print("    正文预览:")
            for line in preview.splitlines():
                print(f"      {line}")
        if item.get("prompt"):
            print("    提示词（复制到网页版 AI）:")
            for line in str(item["prompt"]).splitlines():
                print(f"      {line}")


def cmd_doctor(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    try:
        settings = load_settings()
    except ClipError as err:
        return _report_error(err, as_json)
    report = run_doctor(settings)
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    else:
        print(format_doctor_report(report))
    return 0 if report.get("ok") else 1


def cmd_fetch(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    try:
        settings = load_settings()
        if args.free:
            settings = _free_settings(settings)
        rows = asyncio.run(_fetch_all(list(args.targets), settings, args.preview, args.free))

        out_dir = _resolve_output_dir(settings, args.out)
        items: list[dict[str, Any]] = []
        for target, raw, data in rows:
            data["target"] = target
            if args.save:
                data["saved_path"] = str(save_raw_markdown(raw, out_dir))
            if args.prompt:
                data["prompt"] = build_prompt_bundle(raw, args.template)
            items.append(data)
    except ClipError as err:
        return _report_error(err, as_json)

    if as_json:
        payload = {
            "ok": True,
            "mode": "free" if args.free else "auto",
            "preview": bool(args.preview),
            "count": len(items),
            "results": items,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        _print_fetch_human(items)
    return 0


def cmd_push(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    md_path = Path(args.md_path).expanduser()
    if not md_path.is_file():
        message = f"本地文件不存在：{md_path}"
        if as_json:
            payload = {"ok": False, "error_code": "E_PUSH_LOCAL_FILE", "message": message}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(message, file=sys.stderr)
        return 1
    try:
        settings = load_settings()
        outcome = push_markdown(md_path, settings, args.dir or "")
    except ClipError as err:
        code = _report_error(err, as_json)
        if not as_json:
            print(f"推送失败，但本地文件安全：{md_path}（内容未被改动，修好后重跑即可）", file=sys.stderr)
        return code
    except (ValueError, OSError) as err:
        message = f"推送失败：{err}"
        if as_json:
            payload = {"ok": False, "error_code": "E_PUSH_FAILED", "message": message}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(message, file=sys.stderr)
            print(f"本地文件安全：{md_path}（内容未被改动，修好后重跑即可）", file=sys.stderr)
        return 1

    result = "" if outcome is None else str(outcome)
    skipped = result == "skipped"
    if as_json:
        payload = {
            "ok": True,
            "skipped": skipped,
            "doc_id": "" if skipped else result,
            "md_path": str(md_path),
            "dir": args.dir or "",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif skipped:
        print(f"同一来源已在思源存在，跳过重复推送：{md_path}")
    else:
        print(f"已推送到思源，文档 ID：{result}")
        print(f"本地文件保持原样：{md_path}")
    return 0


def _estimate_counts(payload: Mapping[str, Any]) -> dict[str, int]:
    """按 detect 层给的 summary 汇总四档数量，缺项按 0 处理。"""
    summary = payload.get("summary")
    if not isinstance(summary, Mapping):
        summary = {}
    return {bucket: int(summary.get(bucket) or 0) for bucket, _ in ESTIMATE_BUCKETS}


def _privacy_text(payload: Mapping[str, Any]) -> str:
    """把 data_destination 里的服务地址摊平成一句人类能读的去向说明。"""
    destination = payload.get("data_destination")
    if isinstance(destination, Mapping):
        parts = [f"{key}: {value}" for key, value in destination.items() if value]
        if parts:
            return "；".join(parts)
    return "本地判重与抓取，不上传任何内容"


def _print_estimate_human(payload: Mapping[str, Any]) -> None:
    counts = _estimate_counts(payload)
    total = int(payload.get("total") or sum(counts.values()))
    print(f"共 {total} 个目标，去向如下：")
    for bucket, label in ESTIMATE_BUCKETS:
        print(f"  {label}: {counts[bucket]}")
    print(f"隐私去向: {_privacy_text(payload)}")
    pricing = str(payload.get("pricing_note") or "").strip()
    print(f"估价说明: {pricing or '前两档免费，后两档需你同意后才会花钱'}")


def cmd_estimate(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    try:
        settings = load_settings()
        payload = estimate_targets(list(args.targets), settings)
    except ClipError as err:
        return _report_error(err, as_json)

    data = _as_dict(payload)
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    else:
        _print_estimate_human(data)
    return 0


def cmd_distill(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    md_path = Path(args.md_path).expanduser()
    if not md_path.is_file():
        message = f"本地文件不存在：{md_path}"
        if as_json:
            payload = {"ok": False, "error_code": "E_DISTILL_LOCAL_FILE", "message": message}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(message, file=sys.stderr)
        return 1

    try:
        settings = load_settings()
        if args.free:
            settings = _free_settings(settings)
        raw = asyncio.run(
            distill_markdown(
                md_path,
                settings,
                template_name=args.template,
                on_overflow=args.overflow,
                free_only=args.free,
            )
        )
    except ClipError as err:
        return _report_error(err, as_json)
    except (ValueError, OSError) as err:
        message = f"提炼失败：{err}"
        if as_json:
            payload = {"ok": False, "error_code": "E_DISTILL_FAILED", "message": message}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(message, file=sys.stderr)
            print(f"原文安全：{md_path}（内容未被改动，修好后重跑即可）", file=sys.stderr)
        return 1

    data = _as_dict(raw)
    note_path = Path(str(data.get("saved_path") or md_path))
    try:
        note_text = note_path.read_text(encoding="utf-8")
    except OSError:
        note_text = ""
    warnings = validate_note(note_text)
    data["warnings"] = warnings
    data["md_path"] = str(md_path)
    ok = bool(data.get("ok", True))

    if as_json:
        payload: dict[str, Any] = {
            "mode": "free" if args.free else "auto",
            "template": args.template,
            "overflow": args.overflow,
            "max_chars": DEFAULT_MAX_CHARS,
        }
        payload.update(data)
        payload["warnings"] = warnings
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return 0 if ok else 1

    if not ok:
        print(f"提炼失败，原文未改动：{note_path}")
        print(f"原因：{data.get('error') or '大模型调用未成功'}")
        return 1
    print(f"已提炼并写回：{note_path}")
    print(f"模式：{data.get('mode') or 'distilled'}（模板 {args.template}，超长处理 {args.overflow}）")
    if args.free:
        print("本次零费用：--free 已清空付费密钥")
    if data.get("paid_service_used"):
        print(f"付费服务: {data['paid_service_used']}")
    if warnings:
        print("质量提醒：")
        for warning in warnings:
            print(f"  - {warning}")
    else:
        print("质量校验通过：来源字段齐全，覆盖说明完整")
    return 0


def _batch_counts(summary: Mapping[str, Any]) -> dict[str, int]:
    """读完成/跳过/失败/暂停四档数量，兼容 counts / stats / 顶层扁平写法。"""
    nested = summary.get("counts")
    if not isinstance(nested, Mapping):
        nested = summary.get("stats")
    if not isinstance(nested, Mapping):
        nested = {}
    counts: dict[str, int] = {}
    for key, _ in BATCH_COUNTS:
        if key == "done":
            raw = nested.get("done", summary.get("done", summary.get("completed", nested.get("completed", 0))))
        else:
            raw = nested.get(key, summary.get(key, 0))
        counts[key] = int(raw or 0)
    return counts


def _tripped_platforms(summary: Mapping[str, Any]) -> list[str]:
    """读出本轮已熔断的平台名，没有则为空列表。"""
    for key in TRIPPED_PLATFORM_KEYS:
        value = summary.get(key)
        if value:
            return [str(item) for item in value]
    return []


def _print_batch_human(
    summary: Mapping[str, Any],
    counts: Mapping[str, int],
    report_file: Path,
    state_file: Path,
) -> None:
    total = int(summary.get("total") or sum(counts.values()))
    print(f"批量任务结束：共 {total} 条")
    print("  " + "  ".join(f"{label}: {counts[key]}" for key, label in BATCH_COUNTS))
    tripped = _tripped_platforms(summary)
    if tripped:
        print(f"已熔断平台：{'、'.join(tripped)}（本轮不再重试该平台，修好后用 --retry-failed 精准续跑）")
    print(f"报告：{report_file}")
    print(f"状态文件：{state_file}")
    if counts["failed"] or counts["paused"]:
        print("有失败或暂停的条目：加 --retry-failed 只重跑这些，已完成的不会重复花钱。")


def cmd_batch(args: argparse.Namespace) -> int:
    """批量跑一个链接清单。

    run_batch 契约：run_batch(targets, *, settings, out_dir, state_file, template,
    overflow, distill, free_only, push_dir, concurrency, retry_failed_only)，
    返回含 completed / skipped / failed / paused 与熔断平台的 summary（同步或异步均可）。
    """
    as_json = bool(getattr(args, "json", False))
    urls_path = Path(args.urls_file).expanduser()
    if not urls_path.is_file():
        return _report_error(
            ClipError(
                "E_BATCH_URLS_FILE",
                f"URL 列表文件不存在：{urls_path}",
                "把链接每行一条写进该文件，空行与 # 开头的行会被忽略",
            ),
            as_json,
        )
    if run_batch is None:  # pragma: no cover - 只在 batch 模块未随包安装时命中
        return _report_error(
            ClipError(
                "E_BATCH_UNAVAILABLE",
                "批量模块未编译进当前安装包",
                "重新安装最新版本：uv sync",
            ),
            as_json,
        )

    free_only = not bool(args.allow_paid)
    if args.distill and free_only:
        return _report_error(
            ClipError(
                E_PAID_BLOCKED,
                "启用自动提炼需要付费大模型授权",
                "加上 --allow-paid 确认授权，或先不加 --distill 免费采集原文",
            ),
            as_json,
        )

    try:
        settings = load_settings()
        out_dir = _resolve_output_dir(settings, args.out)
        state_file = (
            Path(args.state).expanduser() if args.state else out_dir / ".batch_state.jsonl"
        )
        report_file = (
            Path(args.report).expanduser() if args.report else out_dir / "batch_report.md"
        )
        targets = list(load_urls_file(urls_path))
        if free_only:
            settings = _free_settings(settings)
        out_dir.mkdir(parents=True, exist_ok=True)
        outcome = run_batch(
            targets=targets,
            settings=settings,
            output_dir=out_dir,
            state_file=state_file,
            template_name=args.template,
            on_overflow=args.overflow,
            distill=bool(args.distill),
            free_only=free_only,
            push_dir=args.push_dir or "",
            concurrency=int(args.concurrency),
            retry_failed_only=bool(args.retry_failed),
        )
        if inspect.isawaitable(outcome):
            outcome = asyncio.run(outcome)
        summary = _as_dict(outcome)
    except ClipError as err:
        return _report_error(err, as_json)
    except (ValueError, OSError) as err:
        message = f"批量任务失败：{err}"
        if as_json:
            payload = {"ok": False, "error_code": "E_BATCH_FAILED", "message": message}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(message, file=sys.stderr)
        return 1

    summary["report_path"] = str(report_file)
    try:
        write_batch_report(summary, report_file)
    except (ValueError, OSError) as err:
        print(f"报告写入失败：{err}", file=sys.stderr)
        print(f"进度已保存在状态文件，重跑即可续上：{state_file}", file=sys.stderr)

    counts = _batch_counts(summary)
    code = 1 if counts["failed"] or counts["paused"] else 0
    if as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        _print_batch_human(summary, counts, report_file, state_file)
    return code


def _favorites_params(raw: str) -> dict[str, str]:
    """解析 --params 的 JSON 对象，供收藏夹接口透传附加查询参数。"""
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise argparse.ArgumentTypeError(f"--params 必须是合法 JSON 对象：{err}") from err
    if not isinstance(data, dict):
        raise argparse.ArgumentTypeError('--params 必须是 JSON 对象，例如 \'{"count": 20}\'')
    return {str(key): str(value) for key, value in data.items()}


def _favorites_items(data: Any) -> list[dict[str, Any]]:
    """从 DTK 返回里尽量挑出条目列表，兼容列表与常见嵌套信封字段。"""
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("items", "list", "results", "entries", "data", "result"):
            value = data.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        for key in ("data", "result", "results"):
            value = data.get(key)
            if isinstance(value, dict):
                found = _favorites_items(value)
                if found:
                    return found
    return []


def _print_favorites_human(payload: Mapping[str, Any]) -> None:
    data = payload.get("data")
    items = _favorites_items(data)
    print(f"抖音收藏夹：{payload.get('action')}（{payload.get('endpoint')}）")
    if not items:
        print("未解析到列表条目，原始返回：")
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        return
    print(f"共 {len(items)} 条：")
    for index, item in enumerate(items, 1):
        title = (
            item.get("title")
            or item.get("desc")
            or item.get("name")
            or item.get("collection_name")
            or "(无标题)"
        )
        author = item.get("author")
        if isinstance(author, dict):
            author = author.get("nickname") or author.get("name") or ""
        ident = item.get("aweme_id") or item.get("id") or item.get("collection_id") or ""
        line = f"[{index}] {title}"
        if author:
            line += f" - {author}"
        if ident:
            line += f" ({ident})"
        print(line)


def cmd_douyin_favorites(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    try:
        settings = load_settings()
        payload = asyncio.run(
            fetch_favorites(
                args.action,
                settings,
                collection_id=args.collection_id,
                identity=args.identity,
                extra_params=args.params or {},
            )
        )
    except ClipError as err:
        return _report_error(err, as_json)
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        _print_favorites_human(payload)
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=False, help="输出机器可读 JSON")

    parser = argparse.ArgumentParser(
        prog="clip-distill",
        description="极简内容采集与知识提炼：网页/公众号/B站/抖音 -> Markdown / 思源",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_global",
        default=False,
        help="输出机器可读 JSON",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("doctor", parents=[common], help="环境体检，分成基础免费 / 可选增强三档")

    fetch = sub.add_parser("fetch", parents=[common], help="采集一个或多个目标")
    fetch.add_argument("targets", nargs="+", help="URL 或本地音视频路径")
    fetch.add_argument("--preview", action="store_true", help="只取标题/时长/简介，用于先筛再转")
    fetch.add_argument("--free", action="store_true", help="硬闸：绝不调用付费 ASR / LLM")
    fetch.add_argument("--save", action="store_true", help="把原文直接落盘为 Markdown")
    fetch.add_argument("--out", metavar="DIR", help="落盘目录，默认 settings.output_dir")
    fetch.add_argument("--prompt", action="store_true", help="输出可粘贴到网页版 AI 的提示词包")
    fetch.add_argument(
        "--template",
        choices=TEMPLATES,
        default="tutorial",
        help="提示词模板：tutorial / analysis / article",
    )

    push = sub.add_parser("push", parents=[common], help="把本地 Markdown 推送到思源笔记")
    push.add_argument("md_path", help="要推送的 Markdown 文件")
    push.add_argument("--dir", default="", metavar="SUBDIR", help="思源里的目标目录")

    estimate = sub.add_parser(
        "estimate", parents=[common], help="联网前先算账：判重、抓取与转录的费用预览"
    )
    estimate.add_argument("targets", nargs="+", help="URL 或本地音视频路径")

    distill = sub.add_parser(
        "distill", parents=[common], help="对已落盘的原文重新提炼，不重新抓取和转录"
    )
    distill.add_argument("md_path", help="已落盘的原文 Markdown 文件")
    distill.add_argument(
        "--template",
        choices=TEMPLATES,
        default="article",
        help="提炼模板：tutorial / analysis / article，默认 article",
    )
    distill.add_argument(
        "--overflow",
        choices=OVERFLOW_CHOICES,
        default="error",
        help="原文超过长度上限时的处理：error 报错 / save-raw 存原文 / chunk 分段",
    )
    distill.add_argument("--free", action="store_true", help="硬闸：清空付费密钥，绝不调用付费 LLM")

    batch = sub.add_parser(
        "batch", parents=[common], help="批量跑链接清单，支持断点续跑与按平台熔断"
    )
    batch.add_argument("urls_file", help="链接清单文件，每行一条，空行与 # 开头行忽略")
    batch.add_argument("--out", metavar="DIR", help="落盘目录，默认 settings.output_dir")
    batch.add_argument("--state", metavar="FILE", help="断点状态文件，默认 <out>/.batch_state.jsonl")
    batch.add_argument("--report", metavar="FILE", help="报告文件，默认 <out>/batch_report.md")
    batch.add_argument(
        "--template",
        choices=TEMPLATES,
        default="tutorial",
        help="提炼模板：tutorial / analysis / article",
    )
    batch.add_argument(
        "--overflow",
        choices=OVERFLOW_CHOICES,
        default="error",
        help="原文超过长度上限时的处理：error 报错 / save-raw 存原文 / chunk 分段",
    )
    batch.add_argument(
        "--distill", action="store_true", help="采集后自动提炼（需同时加 --allow-paid）"
    )
    batch.add_argument(
        "--allow-paid", action="store_true", help="授权付费 ASR / LLM；不加则一律免费采集"
    )
    batch.add_argument("--push-dir", metavar="SUBDIR", default="", help="思源里的目标目录")
    batch.add_argument(
        "--concurrency", type=int, default=FETCH_CONCURRENCY, help="并发数，默认 4"
    )
    batch.add_argument(
        "--retry-failed", action="store_true", help="只重跑上次失败/暂停的条目"
    )

    favorites = sub.add_parser(
        "douyin-favorites",
        parents=[common],
        help="抖音收藏夹薄封装：调用 DTK v5 原生收藏夹接口（不写浏览器爬虫）",
    )
    favorites.add_argument(
        "action",
        nargs="?",
        default="bookmarks",
        choices=FAVORITES_ACTIONS,
        help="collections=收藏夹列表 / bookmarks=收藏的视频 / collection=单个收藏夹内容，默认 bookmarks",
    )
    favorites.add_argument(
        "--id", dest="collection_id", default="", help="收藏夹 ID（action=collection 时必填）"
    )
    favorites.add_argument(
        "--identity",
        default="",
        help="DTK 身份 ID（v5.1.4+ 查询账号本人收藏夹必带，留空时回退使用 DTK_IDENTITY_ID）",
    )
    favorites.add_argument(
        "--params",
        type=_favorites_params,
        default=None,
        help='附加查询参数 JSON，例如 \'{"count": 20, "cursor": 0}\'',
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdout()
    args = build_parser().parse_args(argv)
    args.json = bool(getattr(args, "json", False) or getattr(args, "json_global", False))
    command = getattr(args, "command", None) or "doctor"
    if command == "fetch":
        return cmd_fetch(args)
    if command == "push":
        return cmd_push(args)
    if command == "estimate":
        return cmd_estimate(args)
    if command == "distill":
        return cmd_distill(args)
    if command == "batch":
        return cmd_batch(args)
    if command == "douyin-favorites":
        return cmd_douyin_favorites(args)
    return cmd_doctor(args)


if __name__ == "__main__":
    sys.exit(main())
