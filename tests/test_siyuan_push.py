"""scripts/siyuan_push.py 自检测试：mock httpx，不依赖真实思源服务。"""
from __future__ import annotations

import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import siyuan_push  # noqa: E402

HEADER = "---\nsource_key: bili:BV1xx411c7mD\ntitle: 测试标题\n---\n"


class FakeResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def fake_client(calls: list[tuple[str, dict]], replies: dict[str, dict]):
    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url: str, json=None, headers=None):
            path = "/api/" + url.split("/api/", 1)[1]
            calls.append((path, dict(json or {})))
            return FakeResponse(replies[path])

    return Client


@contextmanager
def env(**values: str):
    with patch.object(siyuan_push, "load_dotenv", lambda *a, **k: None), \
         patch.dict(os.environ, values, clear=True):
        yield


def write_md(text: str) -> Path:
    tmp = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
    with tmp:
        tmp.write(text)
    return Path(tmp.name)


def test_skip_existing() -> None:
    calls: list[tuple[str, dict]] = []
    replies = {"/api/query/sql": {"code": 0, "data": [{"root_id": "exist123"}]}}
    md = write_md(HEADER + "# 正文\n内容\n")
    with env(SIYUAN_TOKEN="t", SIYUAN_NOTEBOOK_ID="nb1"), \
         patch.object(siyuan_push.httpx, "Client", fake_client(calls, replies)):
        assert siyuan_push.push_markdown(md) == "skipped"
    md.unlink(missing_ok=True)
    assert [c[0] for c in calls] == ["/api/query/sql"], "查重命中后不应再写入"
    assert "bili:BV1xx411c7mD" in calls[0][1]["stmt"]


def test_create_doc() -> None:
    calls: list[tuple[str, dict]] = []
    replies = {
        "/api/query/sql": {"code": 0, "data": []},
        "/api/filetree/createDocWithMd": {"code": 0, "data": "newdoc456"},
        "/api/attr/setBlockAttrs": {"code": 0, "data": None},
    }
    md = write_md(HEADER + "# 正文\n内容\n")
    with env(SIYUAN_TOKEN="t", SIYUAN_NOTEBOOK_ID="nb1"), \
         patch.object(siyuan_push.httpx, "Client", fake_client(calls, replies)):
        assert siyuan_push.push_markdown(md) == "newdoc456"
    md.unlink(missing_ok=True)
    paths = [c[0] for c in calls]
    assert paths == ["/api/query/sql", "/api/filetree/createDocWithMd", "/api/attr/setBlockAttrs"]
    created = calls[1][1]
    assert created["notebook"] == "nb1" and created["path"] == "/测试标题"
    assert "source_key" not in created["markdown"], "Frontmatter 不应写进思源正文"
    assert "正文" in created["markdown"]
    attrs = calls[2][1]
    assert attrs["id"] == "newdoc456"
    assert attrs["attrs"] == {"custom-source-key": "bili:BV1xx411c7mD"}


def test_sql_single_quote_escaped() -> None:
    calls: list[tuple[str, dict]] = []
    replies = {"/api/query/sql": {"code": 0, "data": [{"root_id": "d1"}]}}
    md = write_md("---\nsource_key: \"web:it's\"\ntitle: 引号\n---\n正文\n")
    with env(SIYUAN_TOKEN="t", SIYUAN_NOTEBOOK_ID="nb1"), \
         patch.object(siyuan_push.httpx, "Client", fake_client(calls, replies)):
        siyuan_push.push_markdown(md)
    md.unlink(missing_ok=True)
    assert "web:it''s" in calls[0][1]["stmt"]


def test_missing_config() -> None:
    md = write_md(HEADER + "正文\n")
    for key, values in (("SIYUAN_TOKEN", {"SIYUAN_NOTEBOOK_ID": "nb1"}),
                        ("SIYUAN_NOTEBOOK_ID", {"SIYUAN_TOKEN": "t"})):
        with env(**values):
            try:
                siyuan_push.push_markdown(md)
            except RuntimeError as exc:
                assert key in str(exc), f"报错未指出缺少 {key}: {exc}"
            else:
                raise AssertionError(f"缺少 {key} 时应报错")
    md.unlink(missing_ok=True)


def test_missing_source_key() -> None:
    md = write_md("---\ntitle: 只有标题\n---\n正文\n")
    with env(SIYUAN_TOKEN="t", SIYUAN_NOTEBOOK_ID="nb1"):
        try:
            siyuan_push.push_markdown(md)
        except RuntimeError as exc:
            assert "source_key" in str(exc)
        else:
            raise AssertionError("缺少 source_key 时应报错")
    md.unlink(missing_ok=True)


def test_business_code_failure() -> None:
    calls: list[tuple[str, dict]] = []
    replies = {"/api/query/sql": {"code": 401, "msg": "auth failed"}}
    md = write_md(HEADER + "正文\n")
    with env(SIYUAN_TOKEN="t", SIYUAN_NOTEBOOK_ID="nb1"), \
         patch.object(siyuan_push.httpx, "Client", fake_client(calls, replies)):
        try:
            siyuan_push.push_markdown(md)
        except RuntimeError as exc:
            assert "401" in str(exc)
        else:
            raise AssertionError("业务 code != 0 时应报错")
    md.unlink(missing_ok=True)


if __name__ == "__main__":
    test_skip_existing()
    test_create_doc()
    test_sql_single_quote_escaped()
    test_missing_config()
    test_missing_source_key()
    test_business_code_failure()
    print("ALL TESTS PASSED")
