"""clip-distill 命令行入口：doctor / fetch / push。

默认输出给人看，--json 输出机器可读结构，供任何 AI Agent 直接解析。
"""
from __future__ import annotations

import argparse
import asyncio
import copy as _copy
import dataclasses
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from clip_distill.config import Settings, load_settings
from clip_distill.doctor import format_doctor_report, run_doctor
from clip_distill.errors import ClipError
from clip_distill.extractors import extract_one
from clip_distill.models import ExtractResult
from clip_distill.sinks.markdown import build_prompt_bundle, save_raw_markdown
from clip_distill.sinks.siyuan import push_markdown

PAID_SETTING_FIELDS = ("asr_api_key", "llm_api_key")
TEMPLATES = ("tutorial", "analysis", "article")
FETCH_CONCURRENCY = 4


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
    return cmd_doctor(args)


if __name__ == "__main__":
    sys.exit(main())
