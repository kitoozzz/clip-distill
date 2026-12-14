"""可选插件：按 custom-source-key 查重后写入思源，重复来源不重复建文档。"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import httpx
import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ATTR = "custom-source-key"


def load_config() -> tuple[str, str, str]:
    load_dotenv(ROOT / ".env")
    base = os.getenv("SIYUAN_API_URL", "http://127.0.0.1:6806").rstrip("/")
    token = os.getenv("SIYUAN_TOKEN", "").strip()
    notebook = os.getenv("SIYUAN_NOTEBOOK_ID", "").strip()
    for name, value in (("SIYUAN_TOKEN", token), ("SIYUAN_NOTEBOOK_ID", notebook)):
        if not value:
            raise RuntimeError(f"未配置 {name}，请在 .env 中补充")
    return base, token, notebook

def _call(client: httpx.Client, base: str, token: str, path: str, payload: dict) -> object:
    resp = client.post(base + path, json=payload, headers={"Authorization": f"Token {token}"})
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"思源接口 {path} 失败: code={data.get('code')} msg={data.get('msg')}")
    return data.get("data")

def push_markdown(md_path: Path, sub_dir: str = "") -> str:
    """推送一篇 Markdown；已有同 source_key 文档时跳过并返回 "skipped"。"""
    text = Path(md_path).read_text(encoding="utf-8")
    front = re.match(r"(?s)\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", text)
    meta = (front and yaml.safe_load(front.group(1))) or {}
    body = front.group(2) if front else text
    source_key = str(meta.get("source_key") or "").strip()
    if not source_key:
        raise RuntimeError(f"Markdown 顶部 YAML 缺少 source_key: {md_path}")
    # 思源把 / 当目录分隔符：标题里的斜杠一律转全角，避免意外建出多级目录
    title = str(meta.get("title") or Path(md_path).stem).strip().replace("/", "／").replace("\\", "＼")
    base, token, notebook = load_config()
    stmt = "SELECT root_id FROM attributes WHERE name='{}' AND value='{}' LIMIT 1".format(
        ATTR, source_key.replace("'", "''"))
    with httpx.Client(timeout=30) as client:
        rows = _call(client, base, token, "/api/query/sql", {"stmt": stmt}) or []
        if rows:
            print(f"已存在，跳过写入: {rows[0].get('root_id')}")
            return "skipped"
        path = "/" + "/".join(p for p in (sub_dir.strip().strip("/"), title) if p)
        payload = {"notebook": notebook, "path": path, "markdown": body}
        doc_id = _call(client, base, token, "/api/filetree/createDocWithMd", payload)
        _call(client, base, token, "/api/attr/setBlockAttrs", {"id": doc_id, "attrs": {ATTR: source_key}})
    print(f"已写入思源: {doc_id}（目录 {path}）")
    return str(doc_id)

def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="把 Markdown 按 source_key 查重后写入思源")
    ap.add_argument("md_path", type=Path)
    ap.add_argument("--dir", default="", help="目标子目录（如 'AI与项目开发'），留空写根级")
    args = ap.parse_args()
    push_markdown(args.md_path, args.dir)


if __name__ == "__main__":
    main()
