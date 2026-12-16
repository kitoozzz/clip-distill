"""M3 batch 子命令自检：免费硬闸、付费授权、失败续跑与退出码。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from clip_distill import cli
from clip_distill.errors import E_PAID_BLOCKED


def _summary(**overrides: Any) -> dict[str, Any]:
    """一份典型批量汇总，按需覆盖某几档计数。"""
    data: dict[str, Any] = {
        "total": 3,
        "completed": 2,
        "skipped": 1,
        "failed": 0,
        "paused": 0,
        "tripped_platforms": [],
    }
    data.update(overrides)
    return data


@pytest.fixture(autouse=True)
def batch_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """干净环境：密钥清空、输出目录落在临时目录，链接清单先准备好。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "clip_distill.config.default_user_env_path",
        lambda: tmp_path / "nonexistent.env",
    )
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "notes"))
    for key in ("ASR_API_KEY", "LLM_API_KEY", "SIYUAN_TOKEN", "SIYUAN_NOTEBOOK_ID"):
        monkeypatch.setenv(key, "")
    urls_file = tmp_path / "urls.txt"
    urls_file.write_text(
        "# 每行一条链接\nhttps://example.com/a\n\nhttps://example.com/b\n",
        encoding="utf-8",
    )
    return urls_file


def _patch_batch_module(
    monkeypatch: pytest.MonkeyPatch,
    targets: list[str],
    summary: dict[str, Any],
    calls: dict[str, Any],
    reports: list[tuple[dict[str, Any], Path]],
) -> None:
    """替换 batch 模块三个入口，记录 CLI 实际传下去的参数。"""

    async def fake_run_batch(**kwargs: Any) -> dict[str, Any]:
        calls.update(kwargs)
        return dict(summary)

    def fake_write_report(data: dict[str, Any], report_path: Path | str) -> None:
        path = Path(report_path)
        reports.append((dict(data), path))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# 批量报告\n", encoding="utf-8")

    monkeypatch.setattr(cli, "load_urls_file", lambda path: list(targets))
    monkeypatch.setattr(cli, "run_batch", fake_run_batch)
    monkeypatch.setattr(cli, "write_batch_report", fake_write_report)


def test_cli_batch_json_defaults_to_free_only(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    batch_env: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("ASR_API_KEY", "sk-paid-asr-not-allowed")
    monkeypatch.setenv("LLM_API_KEY", "sk-paid-llm-not-allowed")
    calls: dict[str, Any] = {}
    reports: list[tuple[dict[str, Any], Path]] = []
    _patch_batch_module(
        monkeypatch,
        ["https://example.com/a", "https://example.com/b"],
        _summary(),
        calls,
        reports,
    )

    code = cli.main(["batch", str(batch_env), "--json"])
    payload = json.loads(capsys.readouterr().out)

    out_dir = tmp_path / "notes"
    assert code == 0
    assert calls["targets"] == ["https://example.com/a", "https://example.com/b"]
    assert calls["free_only"] is True, "不加 --allow-paid 时默认绝不花钱"
    assert calls["distill"] is False
    assert calls["retry_failed_only"] is False
    assert calls["settings"].asr_api_key == "" and calls["settings"].llm_api_key == ""
    assert calls["output_dir"] == out_dir
    assert calls["state_file"] == out_dir / ".batch_state.jsonl"
    assert calls["template_name"] == "tutorial"
    assert payload["completed"] == 2
    assert payload["skipped"] == 1
    assert payload["report_path"] == str(out_dir / "batch_report.md")
    assert reports and reports[0][1] == out_dir / "batch_report.md"
    assert payload["failed"] == 0, "全成功或跳过应返回 0"


def test_cli_batch_distill_blocked_without_allow_paid(
    monkeypatch: pytest.MonkeyPatch,
    batch_env: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-real-key")
    run_batch = MagicMock()
    monkeypatch.setattr(cli, "run_batch", run_batch)

    code = cli.main(["batch", str(batch_env), "--distill", "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert code == 1
    assert payload["error_code"] == E_PAID_BLOCKED
    assert payload["message"] == "启用自动提炼需要付费大模型授权"
    assert "--allow-paid" in payload["next_step"]
    run_batch.assert_not_called()


def test_cli_batch_retry_failed_passthrough(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    batch_env: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-real-key")
    calls: dict[str, Any] = {}
    reports: list[tuple[dict[str, Any], Path]] = []
    _patch_batch_module(monkeypatch, ["https://example.com/a"], _summary(), calls, reports)

    code = cli.main(
        [
            "batch",
            str(batch_env),
            "--retry-failed",
            "--allow-paid",
            "--template",
            "analysis",
            "--overflow",
            "chunk",
            "--push-dir",
            "AI与项目开发",
            "--concurrency",
            "2",
            "--json",
        ]
    )
    capsys.readouterr()

    assert code == 0
    assert calls["retry_failed_only"] is True
    assert calls["free_only"] is False, "显式 --allow-paid 时不该再清空密钥"
    assert calls["settings"].llm_api_key == "sk-real-key"
    assert calls["template_name"] == "analysis"
    assert calls["on_overflow"] == "chunk"
    assert calls["push_dir"] == "AI与项目开发"
    assert calls["concurrency"] == 2


def test_cli_batch_missing_urls_file_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_batch = MagicMock()
    monkeypatch.setattr(cli, "run_batch", run_batch)
    missing = tmp_path / "没有这个清单.txt"

    code = cli.main(["batch", str(missing), "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert code == 1
    assert payload["error_code"] == "E_BATCH_URLS_FILE"
    assert "不存在" in payload["message"]
    assert str(missing) in payload["message"]
    run_batch.assert_not_called()


def test_cli_batch_missing_urls_file_human(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "run_batch", MagicMock())
    missing = tmp_path / "没有这个清单.txt"

    code = cli.main(["batch", str(missing)])
    captured = capsys.readouterr()

    assert code == 1
    assert "不存在" in captured.err
    assert "错误码：E_BATCH_URLS_FILE" in captured.err
    assert str(missing) in captured.err


def test_cli_batch_human_reports_failures_and_tripped_platforms(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    batch_env: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: dict[str, Any] = {}
    reports: list[tuple[dict[str, Any], Path]] = []
    _patch_batch_module(
        monkeypatch,
        ["https://example.com/a"],
        _summary(completed=1, skipped=0, failed=1, paused=1, tripped_platforms=["douyin"]),
        calls,
        reports,
    )

    code = cli.main(["batch", str(batch_env)])
    out = capsys.readouterr().out

    assert code == 1, "有失败或暂停条目时必须返回 1"
    assert "完成: 1" in out and "跳过: 0" in out
    assert "失败: 1" in out and "暂停: 1" in out
    assert "已熔断平台：douyin" in out
    assert "--retry-failed" in out
    assert str(tmp_path / "notes" / "batch_report.md") in out
