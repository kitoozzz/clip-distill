"""doctor 与 cli 的契约测试：极简环境下仍判免费可用，--json / 人类输出都不崩。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from clip_distill import cli, doctor
from clip_distill.config import load_settings
from clip_distill.errors import E_WECHAT_BLOCKED, ClipError

EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF]")
BASE_DIR_ENV_KEY = "OUTPUT_DIR"


@pytest.fixture(autouse=True)
def minimal_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """模拟新用户机器：没有 ffmpeg、没有任何密钥、没有思源，也不能联网。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "clip_distill.config.default_user_env_path",
        lambda: tmp_path / "nonexistent.env",
    )
    monkeypatch.setenv("PATH", str(tmp_path / "no-bin"))
    monkeypatch.setenv(BASE_DIR_ENV_KEY, str(tmp_path / "notes"))
    for key in (
        "ASR_API_KEY",
        "ASR_API_BASE",
        "LLM_API_KEY",
        "DTK_API_URL",
        "DTK_API_KEY",
        "DTK_IDENTITY_ID",
        "SIYUAN_TOKEN",
        "SIYUAN_NOTEBOOK_ID",
        "SIYUAN_API_URL",
        "YTDLP_COOKIES_FILE",
        "YTDLP_COOKIES_FROM_BROWSER",
    ):
        monkeypatch.setenv(key, "")
    return tmp_path


def _fake_result(title: str = "测试文章") -> dict[str, Any]:
    return {
        "source_key": "web:abc123",
        "platform": "web",
        "title": title,
        "author": "某作者",
        "url": "https://example.com/a",
        "text": "这是正文。\n第二段。",
        "cached": False,
    }


def _make_clip_error() -> ClipError:
    return ClipError(
        code=E_WECHAT_BLOCKED,
        message="公众号要求验证，未取到正文",
        next_step="在浏览器里打开文章完成验证后重试",
        saved_artifacts=[],
    )


def test_doctor_minimal_env_keeps_free_web_ready(minimal_env: Path) -> None:
    report = doctor.run_doctor(load_settings())

    assert report["ok"] is True
    assert "free_web" in report["ready_modes"]
    assert "prompt_export" in report["ready_modes"]
    assert "asr_transcribe" not in report["ready_modes"]

    checks = {item["name"]: item for item in report["checks"]}
    assert checks["python_version"]["status"] == "ok"
    assert checks["output_dir"]["status"] == "ok"
    assert checks["ffmpeg"]["status"] == "missing"
    assert checks["asr_api_key"]["status"] == "missing"
    assert checks["llm_api_key"]["status"] == "missing"
    assert checks["dtk_api_url"]["status"] == "missing"
    assert checks["siyuan_token"]["status"] == "missing"

    for item in report["checks"]:
        assert item["status"] in {"ok", "warn", "missing"}
        for field in ("name", "required_for", "detail", "fix_hint"):
            assert field in item


def test_dtk_missing_reports_missing_with_setup_hint(minimal_env: Path) -> None:
    report = doctor.run_doctor(load_settings())

    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]
    assert check["status"] == "missing"
    assert "未配置 DTK_API_URL" in check["detail"]
    assert "抓抖音必配 DTK" in check["detail"]
    assert "docs/dtk-setup.md" in check["fix_hint"]
    assert "DTK_API_URL" in check["fix_hint"]
    assert "douyin_engine" not in report["ready_modes"]


def test_dtk_configured_reachable_reports_ok(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        calls.append((url, kwargs))
        return httpx.Response(200, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "ok"
    assert "http://127.0.0.1:8000" in check["detail"]
    assert "200" in check["detail"]
    assert "douyin_engine" in report["ready_modes"]
    assert calls[0][0] == "http://127.0.0.1:8000"
    assert calls[0][1]["timeout"] == 2.0
    assert calls[0][1]["trust_env"] is False


def test_dtk_configured_unreachable_reports_warn(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "https://dtk.example.com")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "warn"
    assert "https://dtk.example.com" in check["detail"]
    assert "ConnectError" in check["detail"]
    assert "Docker" in check["fix_hint"]
    assert "DTK_API_URL" in check["fix_hint"]
    assert "douyin_engine" not in report["ready_modes"]


def test_dtk_401_unauthorized_reports_warn_with_setup_hint(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000/api/v1/douyin/video")
    monkeypatch.setenv("DTK_API_KEY", "bad-key")
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        calls.append((url, kwargs))
        return httpx.Response(
            401,
            json={"error": {"code": "UNAUTHENTICATED", "message": "invalid token"}},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "warn"
    assert "401" in check["detail"]
    assert "UNAUTHENTICATED" in check["detail"]
    assert "DTK_API_KEY" in check["detail"]
    assert "docs/dtk-setup.md" in check["fix_hint"]
    assert "douyin_engine" not in report["ready_modes"]
    assert calls[0][0] == "http://127.0.0.1:8000/api/v1/douyin/trending"
    assert calls[0][1]["headers"] == {"Authorization": "Bearer bad-key"}
    assert calls[0][1]["trust_env"] is False


def test_dtk_with_api_key_probes_trending_and_reports_ok(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000/api/v1/douyin/video")
    monkeypatch.setenv("DTK_API_KEY", "good-key")
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        calls.append((url, kwargs))
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "ok"
    assert "douyin_engine" in report["ready_modes"]
    assert calls[0][0] == "http://127.0.0.1:8000/api/v1/douyin/trending"
    assert calls[0][1]["headers"] == {"Authorization": "Bearer good-key"}
    assert calls[0][1]["trust_env"] is False


def test_dtk_identity_pool_exhausted_reports_warn(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": "IDENTITY_POOL_EXHAUSTED",
                    "message": "no available identity",
                }
            },
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "warn"
    assert "IDENTITY_POOL_EXHAUSTED" in check["detail"]
    assert "browser profile" in check["detail"]
    assert "docs/dtk-setup.md" in check["fix_hint"]
    assert "小号 Cookie" in check["fix_hint"]
    assert "douyin_engine" not in report["ready_modes"]


def test_doctor_cli_json_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["doctor", "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["ok"] is True
    assert "free_web" in payload["ready_modes"]
    assert payload["checks"]


def test_doctor_global_json_flag_also_works(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--json", "doctor"])
    assert code == 0
    assert json.loads(capsys.readouterr().out)["ready_modes"]


def test_doctor_human_report_is_plain_text() -> None:
    text = doctor.format_doctor_report(doctor.run_doctor(load_settings()))

    assert "基础免费采集" in text
    assert "现在就能用" in text
    assert "ffmpeg" in text
    assert not EMOJI.search(text)


def test_cli_fetch_free_save_json(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, Any] = {}

    async def fake_extract_one(
        target: str,
        *,
        settings: Any = None,
        preview: bool = False,
        free_only: bool = False,
    ) -> dict[str, Any]:
        captured["settings"] = settings
        captured["preview"] = preview
        captured["free_only"] = free_only
        return _fake_result()

    def fake_save(result: Any, out_dir: Any = None) -> Path:
        captured["out_dir"] = Path(out_dir)
        path = Path(out_dir) / "测试文章.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("正文", encoding="utf-8")
        return path

    monkeypatch.setenv("ASR_API_KEY", "should-be-blocked")
    monkeypatch.setattr(cli, "extract_one", fake_extract_one)
    monkeypatch.setattr(cli, "save_raw_markdown", fake_save)

    code = cli.main(["fetch", "https://example.com/a", "--free", "--save", "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["mode"] == "free"
    assert payload["count"] == 1
    saved_path = payload["results"][0]["saved_path"]
    assert saved_path == str(minimal_env / "notes" / "测试文章.md")
    assert Path(saved_path).is_file()
    # --free 硬闸：付费密钥不能传到采集层，free_only 必须置真
    assert captured["free_only"] is True
    assert not (getattr(captured["settings"], "asr_api_key", "") or "")


def test_cli_fetch_multiple_targets_keep_order(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake_extract_one(
        target: str,
        *,
        settings: Any = None,
        preview: bool = False,
        free_only: bool = False,
    ) -> dict[str, Any]:
        return _fake_result(title=f"标题 {target[-1]}")

    monkeypatch.setattr(cli, "extract_one", fake_extract_one)

    code = cli.main(
        ["fetch", "https://example.com/1", "https://example.com/2", "--preview", "--json"]
    )
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["count"] == 2
    assert [row["title"] for row in payload["results"]] == ["标题 1", "标题 2"]


def test_cli_fetch_prompt_bundle(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake_extract_one(target: str, **kwargs: Any) -> dict[str, Any]:
        return _fake_result()

    monkeypatch.setattr(cli, "extract_one", fake_extract_one)
    monkeypatch.setattr(
        cli,
        "build_prompt_bundle",
        lambda result, template="tutorial": f"PROMPT-BUNDLE[{template}]",
    )

    code = cli.main(
        ["fetch", "https://example.com/a", "--prompt", "--template", "analysis", "--json"]
    )
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["results"][0]["prompt"] == "PROMPT-BUNDLE[analysis]"


def test_cli_fetch_clip_error_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    err = _make_clip_error()

    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise err

    monkeypatch.setattr(cli, "extract_one", boom)

    code = cli.main(["fetch", "https://example.com/x", "--json"])
    out = capsys.readouterr().out

    assert code != 0
    assert json.loads(out) == json.loads(json.dumps(err.to_dict(), default=str))


def test_cli_fetch_clip_error_human(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    err = _make_clip_error()

    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise err

    monkeypatch.setattr(cli, "extract_one", boom)

    code = cli.main(["fetch", "https://example.com/x"])
    captured = capsys.readouterr()

    assert code != 0
    assert err.format_human() in (captured.out + captured.err)


def test_cli_push_clip_error_keeps_local_file_safe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    err = _make_clip_error()
    md_path = tmp_path / "note.md"
    md_path.write_text("# 标题", encoding="utf-8")

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise err

    monkeypatch.setattr(cli, "push_markdown", boom)

    code = cli.main(["push", str(md_path), "--dir", "01 待分类"])
    captured = capsys.readouterr()

    assert code != 0
    assert "本地文件安全" in (captured.out + captured.err)
    assert md_path.read_text(encoding="utf-8") == "# 标题"


def test_dtk_403_forbidden_scope_reports_warn_not_ok(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("DTK_API_KEY", "good-key")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "error": {
                    "code": "FORBIDDEN_SCOPE",
                    "message": "scope douyin:read required",
                }
            },
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "warn"
    assert "403" in check["detail"]
    assert "FORBIDDEN_SCOPE" in check["detail"]
    assert "docs/dtk-setup.md" in check["fix_hint"]
    assert "douyin_engine" not in report["ready_modes"]


def test_dtk_404_reports_warn_not_ok(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(404, text="not found", request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "warn"
    assert "404" in check["detail"]
    assert "douyin_engine" not in report["ready_modes"]


def test_dtk_check_is_not_mislabeled_as_paid_tier(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["tier"] == doctor.TIER_MEDIA
    assert check["tier"] != doctor.TIER_PAID


def test_doctor_exception_details_are_redacted(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("DTK_API_KEY", "good-key")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.ConnectError(
            "proxy failed: Bearer sk-secret-123456 dtk_live_abcdef1234 "
            "Authorization: Token siyuan-secret-token-987654",
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    detail = {item["name"]: item for item in report["checks"]}["dtk_api_url"]["detail"]

    assert "sk-secret-123456" not in detail
    assert "dtk_live_abcdef1234" not in detail
    assert "siyuan-secret-token-987654" not in detail
    assert "***" in detail


def test_browser_cookie_hint_does_not_recommend_chrome(minimal_env: Path) -> None:
    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}[
        "ytdlp_cookies_from_browser"
    ]

    assert "=chrome" not in check["fix_hint"]
    assert "YTDLP_COOKIES_FILE" in check["fix_hint"]


def test_fix_hints_point_to_user_config_env(minimal_env: Path) -> None:
    report = doctor.run_doctor(load_settings())
    checks = {item["name"]: item for item in report["checks"]}

    for name in (
        "asr_api_key",
        "llm_api_key",
        "dtk_api_url",
        "siyuan_token",
        "siyuan_notebook_id",
        "ytdlp_cookies_file",
    ):
        assert "~/.config/clip-distill/.env" in checks[name]["fix_hint"], name


def test_local_asr_service_up_reports_ok(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASR_API_BASE", "http://127.0.0.1:9000/v1")
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        calls.append((url, kwargs))
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["asr_api_key"]

    assert check["status"] == "ok"
    assert "本地语音服务" in check["detail"]
    assert calls[0][0] == "http://127.0.0.1:9000/v1/models"
    assert calls[0][1]["trust_env"] is False
    assert calls[0][1]["timeout"] == 2.0


def test_local_asr_service_down_reports_warn(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASR_API_BASE", "http://127.0.0.1:9000/v1")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["asr_api_key"]

    assert check["status"] == "warn"
    assert "未启动或不可达" in check["detail"]
    assert "启动本机语音识别服务" in check["fix_hint"]
    assert "asr_transcribe" not in report["ready_modes"]


def test_dtk_auth_me_with_identity_manage_reports_favorites_supported(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("DTK_API_KEY", "good-key")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        if url.endswith("/api/v1/auth/me"):
            return httpx.Response(
                200,
                json={"data": {"scopes": ["douyin:read", "identity:manage"]}},
                request=httpx.Request("GET", url),
            )
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "ok"
    assert "支持公开视频与收藏夹" in check["detail"]
    assert "douyin_engine" in report["ready_modes"]


def test_dtk_auth_me_without_identity_manage_keeps_ok_with_hint(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("DTK_API_KEY", "good-key")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        if url.endswith("/api/v1/auth/me"):
            return httpx.Response(
                200,
                json={"scopes": ["douyin:read"]},
                request=httpx.Request("GET", url),
            )
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "ok"
    assert "仅支持公开视频（查收藏夹需补 identity:manage 权限）" in check["detail"]
    assert "douyin_engine" in report["ready_modes"]


def test_dtk_auth_me_exception_does_not_fail_ok_dtk(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("DTK_API_KEY", "good-key")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        if url.endswith("/api/v1/auth/me"):
            raise httpx.ConnectError("boom", request=httpx.Request("GET", url))
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "ok"
    assert "douyin_engine" in report["ready_modes"]


def test_dtk_auth_me_data_user_scopes_with_identity_manage(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("DTK_API_KEY", "good-key")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        if url.endswith("/api/v1/auth/me"):
            return httpx.Response(
                200,
                json={"data": {"user": {"scopes": ["douyin:read", "identity:manage"]}}},
                request=httpx.Request("GET", url),
            )
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "ok"
    assert "支持公开视频与收藏夹" in check["detail"]
    assert "douyin_engine" in report["ready_modes"]


def test_dtk_auth_me_data_user_scopes_read_only(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("DTK_API_KEY", "good-key")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        if url.endswith("/api/v1/auth/me"):
            return httpx.Response(
                200,
                json={"data": {"user": {"scopes": ["douyin:read"]}}},
                request=httpx.Request("GET", url),
            )
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "ok"
    assert "仅支持公开视频（查收藏夹需补 identity:manage 权限）" in check["detail"]
    assert "douyin_engine" in report["ready_modes"]


def test_dtk_auth_me_data_user_invalid_type_keeps_ok(
    minimal_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DTK_API_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("DTK_API_KEY", "good-key")

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        if url.endswith("/api/v1/auth/me"):
            return httpx.Response(
                200,
                json={"data": {"user": "invalid"}},
                request=httpx.Request("GET", url),
            )
        return httpx.Response(200, json={"data": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(doctor.httpx, "get", fake_get)

    report = doctor.run_doctor(load_settings())
    check = {item["name"]: item for item in report["checks"]}["dtk_api_url"]

    assert check["status"] == "ok"
    assert "支持公开视频" not in check["detail"]
    assert "douyin_engine" in report["ready_modes"]


def test_cli_fetch_surfaces_warnings_in_json_and_human(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    warn_msg = "转录有效文字过少，可能为纯背景音乐或画面烧录字幕"

    async def fake_extract_one(target: str, **kwargs: Any) -> dict[str, Any]:
        result = _fake_result(title="纯音乐短视频")
        result["warnings"] = [warn_msg]
        return result

    monkeypatch.setattr(cli, "extract_one", fake_extract_one)

    code_json = cli.main(["fetch", "https://example.com/bgm", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code_json == 0
    assert payload["results"][0]["warnings"] == [warn_msg]

    code_human = cli.main(["fetch", "https://example.com/bgm"])
    out = capsys.readouterr().out
    assert code_human == 0
    assert f"提醒: {warn_msg}" in out
