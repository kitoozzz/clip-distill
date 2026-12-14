"""M3 批量处理测试：分步断点续跑、按平台熔断与报告。

全部用 mock：不联网、不调用真实 ASR / LLM / 思源。
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from clip_distill import batch
from clip_distill.config import Settings
from clip_distill.errors import E_DOUYIN_403, ClipError
from clip_distill.models import ExtractResult


def make_result(target: str, platform: str, slug: str) -> ExtractResult:
    return ExtractResult(
        source_key=f"{platform}:{slug}",
        platform=platform,
        url=target,
        title=f"{platform} 标题 {slug}",
        author="作者A",
        text=f"{slug} 的原文正文",
    )


def fake_extract(
    results: dict[str, ExtractResult],
    errors: dict[str, Exception] | None = None,
) -> tuple[object, list[str]]:
    """返回（假的 extract_one, 调用记录）；errors 命中的目标直接抛异常。"""
    failures = dict(errors or {})
    calls: list[str] = []

    async def _extract(
        target: str,
        *,
        preview: bool = False,
        free_only: bool = False,
        settings: Settings | None = None,
        client: object = None,
    ) -> ExtractResult:
        calls.append(target)
        if target in failures:
            raise failures[target]
        return results[target]

    return _extract, calls


def state_records(state_file: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in state_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_twenty_mixed_targets_write_state_and_report(tmp_path: Path) -> None:
    """20 条多平台目标并发跑通，state.jsonl 与 report.md 都写出来。"""
    targets: list[str] = []
    results: dict[str, ExtractResult] = {}
    platforms = {
        "douyin": "https://www.douyin.com/video/{}",
        "bilibili": "https://www.bilibili.com/video/BV1{}",
        "wechat": "https://mp.weixin.qq.com/s/{}",
        "web": "https://example.com/post/{}",
    }
    for platform, template in platforms.items():
        for index in range(5):
            slug = f"{platform}{index}"
            target = template.format(slug)
            targets.append(target)
            results[target] = make_result(target, platform, slug)
            assert batch.detect_platform(target) == platform, target

    urls_file = tmp_path / "urls.txt"
    urls_file.write_text(
        "\ufeff# 这是一行注释\n\n" + "\n".join(targets) + "\n\n# 结尾注释\n" + targets[0] + "\n",
        encoding="utf-8",
    )
    urls = batch.load_urls_file(urls_file)
    assert len(urls) == 20, urls
    assert urls == targets

    extractor, calls = fake_extract(results)
    with patch.object(batch, "extract_one", extractor):
        summary = batch.run_batch(
            urls_file=urls_file,
            output_dir=tmp_path,
            settings=Settings(),
            concurrency=4,
        )

    assert len(calls) == 20
    assert summary["ok"] is True
    assert summary["total"] == 20
    assert summary["counts"] == {"done": 20, "skipped": 0, "failed": 0, "paused": 0}
    assert summary["paused_platforms"] == []
    assert Path(summary["state_file"]).name == "state.jsonl"

    records = state_records(Path(summary["state_file"]))
    assert len(records) == 20
    latest = {record["target"]: record for record in records}
    assert set(latest) == set(targets)
    sample = latest[targets[0]]
    for field in (
        "target",
        "platform",
        "status",
        "steps",
        "saved_path",
        "error_code",
        "error",
        "paid_service_used",
        "updated_at",
    ):
        assert field in sample, (field, sample)
    assert sample["steps"] == {
        "extract": "ok",
        "save": "ok",
        "distill": "skipped",
        "push": "skipped",
    }

    saved = list(tmp_path.glob("*.md"))
    assert len(saved) == 20
    assert all(item["saved_path"] for item in summary["items"])

    report = batch.write_batch_report(summary, tmp_path / "report.md")
    text = report.read_text(encoding="utf-8")
    assert report.is_file()
    assert "## 总览" in text
    assert "目标总数：20" in text
    assert "## 成功清单" in text
    assert summary["items"][0]["saved_path"] in text
    assert "无失败或暂停条目。" in text


def test_resume_only_missing_steps(tmp_path: Path) -> None:
    """已成功且文件还在的自动跳过，提炼失败的只补 distill 不重抓。"""
    done_target = "https://www.bilibili.com/video/BV1ok"
    retry_target = "https://mp.weixin.qq.com/s/retry-failed"
    results = {
        done_target: make_result(done_target, "bilibili", "ok"),
        retry_target: make_result(retry_target, "wechat", "retry-failed"),
    }

    async def first_distill(md_path: Path, settings: Settings, **kwargs: object) -> dict:
        if "retry-failed" in Path(md_path).name:
            raise ClipError(
                "E_LLM_KEY_MISSING",
                "调用失败：api_key=secret-abc123 无效",
                "补齐 LLM_API_KEY 后用 --retry-failed 重跑",
            )
        return {"ok": True, "saved_path": str(md_path), "paid_service_used": ""}

    extractor, first_calls = fake_extract(results)
    with (
        patch.object(batch, "extract_one", extractor),
        patch.object(batch, "distill_markdown", first_distill),
    ):
        first = batch.run_batch(
            targets=[done_target, retry_target],
            output_dir=tmp_path,
            settings=Settings(),
            distill=True,
        )

    assert len(first_calls) == 2
    first_by_target = {item["target"]: item for item in first["items"]}
    assert first_by_target[done_target]["status"] == "done"
    failed = first_by_target[retry_target]
    assert failed["status"] == "failed"
    assert failed["steps"]["extract"] == "ok"
    assert failed["steps"]["save"] == "ok"
    assert failed["steps"]["distill"] == "failed"
    assert Path(failed["saved_path"]).is_file()
    assert "secret-abc123" not in failed["error"]
    assert "***" in failed["error"]

    second_extractor, second_calls = fake_extract(results)

    async def second_distill(md_path: Path, settings: Settings, **kwargs: object) -> dict:
        return {"ok": True, "saved_path": str(md_path), "paid_service_used": ""}

    with (
        patch.object(batch, "extract_one", second_extractor),
        patch.object(batch, "distill_markdown", second_distill),
    ):
        second = batch.run_batch(
            targets=[done_target, retry_target],
            output_dir=tmp_path,
            settings=Settings(),
            distill=True,
        )

    assert second_calls == [], "本地文件仍在时不应重新抓取/转录"
    second_by_target = {item["target"]: item for item in second["items"]}
    assert second_by_target[done_target]["status"] == "skipped"
    resumed = second_by_target[retry_target]
    assert resumed["status"] == "done"
    assert resumed["steps"]["extract"] == "skipped"
    assert resumed["steps"]["save"] == "skipped"
    assert resumed["steps"]["distill"] == "ok"


def test_retry_failed_only_reruns_failed_entries(tmp_path: Path) -> None:
    """--retry-failed 只重跑上次失败/暂停的条目，其他一律跳过。"""
    ok_one = "https://example.com/post/ok-one"
    ok_two = "https://example.com/post/ok-two"
    bad = "https://example.com/post/bad"
    never_run = "https://example.com/post/never"
    results = {
        target: make_result(target, "web", target.rsplit("/", 1)[-1])
        for target in (ok_one, ok_two, bad, never_run)
    }

    extractor, _ = fake_extract(results, {bad: ClipError("E_NO_MEDIA", "页面没有正文", "换一条")})
    with patch.object(batch, "extract_one", extractor):
        first = batch.run_batch(
            targets=[ok_one, ok_two, bad],
            output_dir=tmp_path,
            settings=Settings(),
        )
    assert first["counts"] == {"done": 2, "skipped": 0, "failed": 1, "paused": 0}

    retry_extractor, retry_calls = fake_extract(results)
    with patch.object(batch, "extract_one", retry_extractor):
        second = batch.run_batch(
            targets=[ok_one, ok_two, bad, never_run],
            output_dir=tmp_path,
            settings=Settings(),
            retry_failed_only=True,
        )

    assert retry_calls == [bad], retry_calls
    by_target = {item["target"]: item for item in second["items"]}
    assert by_target[ok_one]["status"] == "skipped"
    assert by_target[ok_two]["status"] == "skipped"
    assert by_target[never_run]["status"] == "skipped"
    assert by_target[bad]["status"] == "done"
    assert second["counts"] == {"done": 1, "skipped": 3, "failed": 0, "paused": 0}


def test_deleted_local_file_is_reprocessed(tmp_path: Path) -> None:
    """上次 done 但本地文件被用户删掉：不能假装成功，必须重新执行。"""
    target = "https://example.com/post/deleted"
    results = {target: make_result(target, "web", "deleted")}

    extractor, _ = fake_extract(results)
    with patch.object(batch, "extract_one", extractor):
        first = batch.run_batch(
            targets=[target], output_dir=tmp_path, settings=Settings()
        )
    saved = Path(first["items"][0]["saved_path"])
    assert saved.is_file()
    saved.unlink()

    retry_extractor, retry_calls = fake_extract(results)
    with patch.object(batch, "extract_one", retry_extractor):
        second = batch.run_batch(
            targets=[target], output_dir=tmp_path, settings=Settings()
        )

    assert retry_calls == [target]
    item = second["items"][0]
    assert item["status"] == "done"
    assert item["steps"]["extract"] == "ok"
    assert Path(item["saved_path"]).is_file()


def test_douyin_circuit_breaker_isolated(tmp_path: Path) -> None:
    """抖音连续 3 次 403 后只熔断抖音，B站与网页目标照常全部成功。"""
    douyin = [f"https://www.douyin.com/video/{1000 + index}" for index in range(5)]
    bilibili = [f"https://www.bilibili.com/video/BV1b{index}" for index in range(3)]
    web = [f"https://example.com/post/w{index}" for index in range(3)]

    results: dict[str, ExtractResult] = {}
    for index, target in enumerate(douyin):
        results[target] = make_result(target, "douyin", f"dy{index}")
    for index, target in enumerate(bilibili):
        results[target] = make_result(target, "bilibili", f"bili{index}")
    for index, target in enumerate(web):
        results[target] = make_result(target, "web", f"web{index}")

    errors = {
        target: ClipError(
            E_DOUYIN_403,
            "抖音拒绝访问 403（token=secret-token-xyz）",
            "稍后重试该平台",
        )
        for target in douyin
    }

    extractor, calls = fake_extract(results, errors)
    with patch.object(batch, "extract_one", extractor):
        summary = batch.run_batch(
            targets=douyin + bilibili + web,
            output_dir=tmp_path,
            settings=Settings(),
            circuit_breaker_threshold=3,
        )

    assert summary["paused_platforms"] == ["douyin"]
    assert summary["counts"] == {"done": 6, "skipped": 0, "failed": 3, "paused": 2}
    assert sum(1 for target in calls if target in douyin) == 3, calls

    by_target = {item["target"]: item for item in summary["items"]}
    for target in douyin[:3]:
        assert by_target[target]["status"] == "failed"
        assert by_target[target]["error_code"] == E_DOUYIN_403
        assert "secret-token-xyz" not in by_target[target]["error"]
    for target in douyin[3:]:
        paused = by_target[target]
        assert paused["status"] == "paused"
        assert paused["error_code"] == batch.E_PLATFORM_PAUSED
        assert paused["steps"] == {
            "extract": "pending",
            "save": "pending",
            "distill": "pending",
            "push": "pending",
        }
    for target in bilibili + web:
        assert by_target[target]["status"] == "done"

    report_text = batch.write_batch_report(summary, tmp_path / "report.md").read_text(
        encoding="utf-8"
    )
    assert "## 已暂停平台" in report_text
    assert "clip-distill batch <urls_file> --retry-failed" in report_text
    assert E_DOUYIN_403 in report_text
    assert batch.E_PLATFORM_PAUSED in report_text
    assert "secret-token-xyz" not in report_text
