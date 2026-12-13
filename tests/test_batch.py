"""scripts/batch.py 轻量自检测试（mock 采集、LLM 与思源推送，不依赖外网与真实密钥）。"""
import asyncio
import json
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import yaml  # noqa: E402

import batch  # noqa: E402


def item(url: str, key: str, text: str = "") -> dict:
    return {"source_key": key, "title": f"标题 {key}", "author": "作者A", "platform": "web",
            "url": url, "text": text or f"{key} 的原文正文"}


def llm_client(content: str = "提炼后的正文", error: Exception | None = None):
    """返回可替换 httpx.AsyncClient 的假客户端：post 成功返回内容，或按需抛错。"""
    class Client:
        def __init__(self, *args, **kwargs):
            self.post = AsyncMock(side_effect=self._post)

        async def _post(self, *args, **kwargs):
            if error:
                raise error
            resp = MagicMock()
            resp.json = MagicMock(return_value={"choices": [{"message": {"content": content}}]})
            return resp

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    return Client


def split_note(text: str) -> tuple[dict, str]:
    _, head, body = text.split("---\n", 2)
    return yaml.safe_load(head), body


def test_concurrent_write() -> None:
    peak = {"now": 0, "max": 0}

    async def fetch_one(url, preview, client):
        assert preview is False
        peak["now"] += 1
        peak["max"] = max(peak["max"], peak["now"])
        await asyncio.sleep(0.01)
        peak["now"] -= 1
        return item(url, f"web:k{url.rsplit('/', 1)[-1]}", "原文摘录内容")

    urls = [f"https://example.com/{i}" for i in range(1, 6)]
    with tempfile.TemporaryDirectory() as d, \
            patch.dict(os.environ, {"OUTPUT_DIR": d, "LLM_API_KEY": "test-key", "SIYUAN_TOKEN": ""}), \
            patch.object(batch.fetch, "fetch_one", fetch_one), \
            patch.object(batch.httpx, "AsyncClient", llm_client()):
        summary = asyncio.run(batch.run(urls, Path(d), "tutorial", 3))
        files = sorted(Path(d).glob("*.md"))

        assert summary == {"done": 5, "skipped": 0, "fallback": 0, "failed": 0}, summary
        assert len(files) == 5, [f.name for f in files]
        assert 1 < peak["max"] <= 3, peak

        meta, body = split_note(files[0].read_text(encoding="utf-8"))
        for field in ("title", "source_key", "source_url", "author", "platform", "tags", "captured_at"):
            assert field in meta, meta
        assert meta["tags"] == [] and meta["platform"] == "web"
        assert "提炼后的正文" in body
        assert "<details><summary>原文摘录</summary>" in body and "原文摘录内容" in body


def test_dedup_skip_by_source_key() -> None:
    with tempfile.TemporaryDirectory() as d:
        old = Path(d) / "old_note.md"
        old.write_text("---\ntitle: 旧笔记\nsource_key: web:2\n---\n\n旧内容\n", encoding="utf-8")
        before = old.read_text(encoding="utf-8")
        fetched: list[str] = []

        async def fetch_one(url, preview, client):
            fetched.append(url)
            return item(url, "web:2")

        with patch.dict(os.environ, {"OUTPUT_DIR": d, "LLM_API_KEY": "test-key", "SIYUAN_TOKEN": ""}), \
                patch.object(batch.fetch, "fetch_one", fetch_one), \
                patch.object(batch.httpx, "AsyncClient", llm_client()):
            summary = asyncio.run(batch.run(["https://example.com/2"], Path(d), "tutorial", 2))

        assert summary["skipped"] == 1 and summary["done"] == 0, summary
        assert old.read_text(encoding="utf-8") == before, "已有笔记不应被覆盖"
        assert len(list(Path(d).glob("*.md"))) == 1


def test_llm_failure_fallback() -> None:
    cases = [({"LLM_API_KEY": "test-key"}, llm_client(error=RuntimeError("接口 500"))),
             ({"LLM_API_KEY": ""}, llm_client())]
    for env, client in cases:
        with tempfile.TemporaryDirectory() as d:
            async def fetch_one(url, preview, client=None):
                return item(url, "web:9", "必须保留的原文正文")

            with patch.dict(os.environ, {"OUTPUT_DIR": d, "SIYUAN_TOKEN": "", **env}), \
                    patch.object(batch.fetch, "fetch_one", fetch_one), \
                    patch.object(batch.httpx, "AsyncClient", client):
                summary = asyncio.run(batch.run(["https://example.com/9"], Path(d), "analysis", 1))

            text = (Path(d) / "web_9.md").read_text(encoding="utf-8")
            meta, body = split_note(text)
            assert summary["fallback"] == 1 and summary["done"] == 0, (env, summary)
            assert meta["tags"] == ["待整理"], meta
            assert "必须保留的原文正文" in body
            assert meta["title"] == "标题 web:9"


def test_siyuan_push_called() -> None:
    fake_module = types.ModuleType("siyuan_push")
    fake_module.push_markdown = MagicMock()

    async def fetch_one(url, preview, client):
        return item(url, "web:7", "推送用原文")

    with tempfile.TemporaryDirectory() as d, \
            patch.dict(os.environ, {"OUTPUT_DIR": d, "LLM_API_KEY": "test-key", "SIYUAN_TOKEN": "t"} | {}), \
            patch.dict(sys.modules, {"siyuan_push": fake_module}), \
            patch.object(batch, "PUSH_MODULE", ROOT / "templates" / "tutorial.md"), \
            patch.object(batch.fetch, "fetch_one", fetch_one), \
            patch.object(batch.httpx, "AsyncClient", llm_client()):
        asyncio.run(batch.run(["https://example.com/7"], Path(d), "tutorial", 1))

    assert fake_module.push_markdown.call_count == 1, fake_module.push_markdown.mock_calls
    assert str(fake_module.push_markdown.call_args.args[0]).endswith("web_7.md")


def test_cli_reads_urls_file_and_summary() -> None:
    with tempfile.TemporaryDirectory() as d:
        urls_file = Path(d) / "urls.txt"
        urls_file.write_text("\ufeff# 注释行\n\nhttps://example.com/1\n  https://example.com/2  \n# 又一个注释\n",
                             encoding="utf-8")
        summary = {"done": 2, "skipped": 0, "fallback": 0, "failed": 0}
        fake_run = MagicMock(return_value=summary)
        with patch.object(batch, "load_dotenv"), patch.object(batch, "run", fake_run), \
                patch.object(batch.asyncio, "run", lambda coro: coro), \
                patch.dict(os.environ, {"OUTPUT_DIR": d}), \
                patch.object(sys, "argv", ["batch.py", str(urls_file), "--template", "article", "--concurrency", "2"]):
            batch.main()

        urls, out, tpl, concurrency = fake_run.call_args.args
        assert urls == ["https://example.com/1", "https://example.com/2"], urls
        assert tpl == "article" and concurrency == 2
        assert Path(out) == Path(d)
        assert json.loads(json.dumps(summary, ensure_ascii=False))["done"] == 2


if __name__ == "__main__":
    test_concurrent_write()
    test_dedup_skip_by_source_key()
    test_llm_failure_fallback()
    test_siyuan_push_called()
    test_cli_reads_urls_file_and_summary()
    print("ALL TESTS PASSED")
