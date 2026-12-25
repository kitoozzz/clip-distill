"""核心模块测试：配置加载、脱敏、数据模型与错误对象。"""

from __future__ import annotations

from pathlib import Path

import pytest

from clip_distill.config import is_local_url, load_settings, redact_secret
from clip_distill.errors import (
    E_ASR_KEY_MISSING,
    ClipError,
)
from clip_distill.models import ExtractResult

# 全部由 .env.example 导出的环境变量，测试前一律清空，避免本机配置干扰
ENV_KEYS = [
    "ASR_API_BASE",
    "ASR_API_KEY",
    "ASR_MODEL",
    "ASR_CONCURRENCY",
    "DTK_API_URL",
    "DTK_API_KEY",
    "LLM_API_BASE",
    "LLM_API_KEY",
    "LLM_MODEL",
    "SIYUAN_API_URL",
    "SIYUAN_TOKEN",
    "SIYUAN_NOTEBOOK_ID",
    "OUTPUT_DIR",
    "CACHE_DIR",
    "YTDLP_COOKIES_FROM_BROWSER",
    "YTDLP_COOKIES_FILE",
]


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """清空相关环境变量并切到临时目录，保证从零开始的默认值。"""
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    # 即使项目根目录存在真实 .env，也不允许自动加载，避免测试读到本机密钥
    monkeypatch.setattr("clip_distill.config.find_dotenv", lambda *a, **kw: "")
    monkeypatch.setattr(
        "clip_distill.config.default_user_env_path",
        lambda: tmp_path / "nonexistent.env",
    )


def test_is_local_url() -> None:
    """回环地址忽略大小写，远端地址与空值都不算本机。"""
    assert is_local_url("http://127.0.0.1:6806")
    assert is_local_url("http://LOCALHOST:8000/api")
    assert is_local_url("http://[::1]:8000")
    assert not is_local_url("https://example.com")
    assert not is_local_url("http://localhost.example.com")
    assert not is_local_url("")


def test_load_settings_defaults(clean_env: None) -> None:
    """未配置任何变量时，应拿到 .env.example 里写明的默认值。"""
    settings = load_settings()

    assert settings.asr_api_base == "https://api.siliconflow.cn/v1"
    assert settings.asr_api_key == ""
    assert settings.asr_model == "FunAudioLLM/SenseVoiceSmall"
    assert settings.asr_concurrency == 4
    assert settings.dtk_api_url == ""
    assert settings.llm_api_base == "https://api.deepseek.com/v1"
    assert settings.llm_model == "deepseek-chat"
    assert settings.siyuan_api_url == "http://127.0.0.1:6806"
    assert settings.siyuan_token == ""
    assert settings.output_dir == Path("./notes")
    assert settings.cache_dir == Path("./cache")
    assert settings.ytdlp_cookies_from_browser == ""
    assert settings.ytdlp_cookies_file == ""


def test_load_settings_env_override(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """环境变量应覆盖默认值，空白首尾被去掉，坏整数退回默认值。"""
    monkeypatch.setenv("OUTPUT_DIR", "D:/vault/notes")
    monkeypatch.setenv("CACHE_DIR", "./.tmp-cache")
    monkeypatch.setenv("ASR_API_KEY", "  sk-test-key  ")
    monkeypatch.setenv("ASR_CONCURRENCY", "8")
    monkeypatch.setenv("YTDLP_COOKIES_FILE", "C:/cookies/cookies.txt")

    settings = load_settings()

    assert settings.output_dir == Path("D:/vault/notes")
    assert settings.cache_dir == Path("./.tmp-cache")
    assert settings.asr_api_key == "sk-test-key"
    assert settings.asr_concurrency == 8
    assert settings.ytdlp_cookies_file == "C:/cookies/cookies.txt"

    # 写成非数字时退回默认并发数，不让启动崩掉
    monkeypatch.setenv("ASR_CONCURRENCY", "many")
    assert load_settings().asr_concurrency == 4


def test_load_settings_env_file(clean_env: None, tmp_path: Path) -> None:
    """传入 .env 路径时应从文件读取，且已存在的环境变量优先。"""
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODEL=deepseek-reasoner\nSIYUAN_TOKEN=file-token\n", encoding="utf-8")

    settings = load_settings(env_file)
    assert settings.llm_model == "deepseek-reasoner"
    assert settings.siyuan_token == "file-token"


def test_load_settings_external_env_file_with_env_override(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """工作区外独立密钥文件应被加载，且真实环境变量优先级更高。"""
    external_env = tmp_path / "external" / ".env"
    external_env.parent.mkdir()
    external_env.write_text(
        "LLM_MODEL=deepseek-reasoner\n"
        "SIYUAN_TOKEN=external-token\n"
        "DTK_API_URL=http://127.0.0.1:8888\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("clip_distill.config.default_user_env_path", lambda: external_env)
    monkeypatch.setenv("LLM_MODEL", "env-model")

    settings = load_settings()

    assert settings.llm_model == "env-model"
    assert settings.siyuan_token == "external-token"
    assert settings.dtk_api_url == "http://127.0.0.1:8888"


def test_redact_secret() -> None:
    """Bearer Token、sk- 密钥、Cookie 值与 key=value 形式都应被盖掉。"""
    raw = (
        "Authorization: Bearer sk-live-abcdef123456\n"
        "ASR_API_KEY=sk-proj-987654321\n"
        "Cookie: SESSION=abc123; sid=def456\n"
        "token=plain-secret&page=2\n"
        "错误详情 dtk_live_abcdef1234567890 无效\n"
        "X-API-Key: dtk_header_secret_987654\n"
        "Authorization: Token siyuan-secret-token-987654"
    )

    masked = redact_secret(raw)

    assert "abcdef123456" not in masked
    assert "987654321" not in masked
    assert "abc123" not in masked
    assert "def456" not in masked
    assert "plain-secret" not in masked
    assert "dtk_live_abcdef1234567890" not in masked
    assert "dtk_***" in masked
    assert "siyuan-secret-token-987654" not in masked
    # 字段名保留，方便定位是哪一项配置出了问题
    assert "Authorization" in masked
    assert "ASR_API_KEY" in masked
    assert "Cookie" in masked
    assert "page=2" in masked
    assert "Token ***" in masked


def test_redact_secret_masks_bare_siyuan_token() -> None:
    masked = redact_secret("调用思源失败：Token siyuan-abcdef123456 已失效")
    assert "siyuan-abcdef123456" not in masked
    assert "Token ***" in masked


def test_redact_secret_keeps_plain_text() -> None:
    """不含凭据的普通文本应原样返回，空字符串也不炸。"""
    assert redact_secret("这是一个普通的标题") == "这是一个普通的标题"
    assert redact_secret("") == ""


def test_extract_result_to_dict() -> None:
    """默认字段与自定义字段都应完整出现在字典里。"""
    result = ExtractResult(
        source_key="bilibili:BV1xx411c7mD",
        platform="bilibili",
        url="https://www.bilibili.com/video/BV1xx411c7mD",
        title="示例视频",
    )
    data = result.to_dict()

    assert data["source_key"] == "bilibili:BV1xx411c7mD"
    assert data["content_type"] == "article"
    assert data["coverage"] == "full"
    assert data["cached"] is False
    assert data["partial"] is False
    assert data["paid_service_used"] == ""
    assert data["duration"] == 0
    assert data["warnings"] == []
    assert set(data) == {
        "source_key",
        "platform",
        "url",
        "title",
        "author",
        "content_type",
        "duration",
        "text",
        "description",
        "cached",
        "coverage",
        "partial",
        "missing_reason",
        "paid_service_used",
        "warnings",
    }

    # 改成音频待转录状态后字典跟着变
    result.content_type = "video"
    result.coverage = "audio_only"
    result.duration = 300
    result.paid_service_used = "asr:siliconflow"
    updated = result.to_dict()
    assert updated["content_type"] == "video"
    assert updated["coverage"] == "audio_only"
    assert updated["duration"] == 300
    assert updated["paid_service_used"] == "asr:siliconflow"


def test_clip_error_to_dict() -> None:
    """失败结果应结构化输出，并对 message 自动脱敏。"""
    error = ClipError(
        code=E_ASR_KEY_MISSING,
        message="未配置转录密钥：ASR_API_KEY=sk-secret-123456",
        next_step="在 .env 填写 ASR_API_KEY 后重试",
        saved_artifacts=["notes/示例.md"],
    )
    data = error.to_dict()

    assert data["ok"] is False
    assert data["error_code"] == E_ASR_KEY_MISSING
    assert "sk-secret-123456" not in data["message"]
    assert data["saved_artifacts"] == ["notes/示例.md"]
    assert data["next_step"] == "在 .env 填写 ASR_API_KEY 后重试"
    assert data["help_ref"] == "docs/TROUBLESHOOTING.md#e_asr_key_missing"


def test_clip_error_format_human() -> None:
    """人话输出：先说原因和成果，再给下一步、错误码与手册链接。"""
    error = ClipError(
        code="E_NO_MEDIA",
        message="视频里没有可用音频",
        next_step="换一条带声音的链接重试",
        saved_artifacts=["cache/cover.jpg"],
    )
    text = error.format_human()

    assert "出错了：视频里没有可用音频" in text
    assert "cache/cover.jpg" in text
    assert "下一步：换一条带声音的链接重试" in text
    assert "错误码：E_NO_MEDIA" in text
    assert "docs/TROUBLESHOOTING.md#e_no_media" in text

    # 既是 Exception 也能直接打印原因
    assert isinstance(error, Exception)
    assert str(error) == "视频里没有可用音频"


def test_clip_error_without_artifacts() -> None:
    """没有任何成果可交时，明确写「暂无」而不是留空。"""
    error = ClipError(
        code="E_UNSUPPORTED_TARGET",
        message="暂不支持该链接",
        next_step="改用官方链接重试",
    )
    text = error.format_human()

    assert "已保存的成果：暂无" in text
    assert error.saved_artifacts == []
