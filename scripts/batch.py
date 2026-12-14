"""scripts/batch.py 链接清单并发采集 + LLM 提炼落盘（提炼失败降级保留原文）。"""
import argparse, asyncio, json, os, re, sys
from datetime import datetime
from pathlib import Path

import httpx, yaml
from dotenv import load_dotenv

import fetch

ROOT = Path(__file__).resolve().parents[1]
PUSH_MODULE = ROOT / "scripts" / "siyuan_push.py"

# 转录润色要求（2026-12-14 用户规则）：<details> 里必须是润色稿，不是原始 ASR 文本
POLISH = (
    "\n\n最后，正文末尾必须再附一个折叠块，格式严格照抄（不要加代码围栏、不要改 summary 文字）：\n"
    "<details>\n<summary>原始转录（已润色：修正识别错字并分段，原意未改）</summary>\n\n"
    "把原文按语义分成 8–20 个自然段，每段一个话题；改掉语音识别的同音错字（如 后选股→候选股、人丁盘→盯盘）；"
    "删掉 emoji 残留、乱码、语气词堆叠和无意义重复。但不要改写作者观点、不补充他没说过的事实、"
    "不删有信息量的句子，保留第一人称口语口气；拿不准的专有名词保留原词。\n\n</details>"
)


async def refine(client, tpl: str, meta: dict, raw: str) -> str | None:
    key, base = os.getenv("LLM_API_KEY", "").strip(), os.getenv("LLM_API_BASE", "https://api.deepseek.com/v1").rstrip("/")
    if not (key and tpl.strip()):  # 无密钥或缺模板：直接走「待整理」兜底
        return None
    prompt = f"{tpl}{POLISH}\n\n---\n标题：{meta['title']}\n平台：{meta['platform']}\n作者：{meta['author']}\n\n原文：\n{raw[:24000]}"
    try:
        r = await client.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=120,
                              json={"model": os.getenv("LLM_MODEL", "deepseek-chat"), "temperature": 0.3,
                                    "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return (r.json()["choices"][0]["message"]["content"] or "").strip() or None
    except Exception as e:
        print(f"[warn] LLM 提炼失败：{e}", file=sys.stderr); return None


async def work(url: str, out: Path, tpl: str, sem, client, keys: set[str], sub_dir: str = "") -> str:
    async with sem:
        try:
            data = await fetch.fetch_one(url, preview=False, client=client)
        except Exception as e:
            print(f"[failed] {url}：{e}", file=sys.stderr); return "failed"
        sk = data["source_key"]
        if sk in keys:
            return "skipped"
        keys.add(sk)
        raw = (data.get("text") or "").strip() or "（未获取到正文）"
        clean_title = re.sub(r"\s*[#＃][^\s#＃]*", "", (data.get("title") or "").strip()).strip()
        # 思源把 / 当目录分隔符，标题里的斜杠必须换成全角
        clean_title = clean_title.replace("/", "／").replace("\\", "＼")
        if len(clean_title) > 30:  # 抖音标题常带整段简介，截到第一处断句
            cut = re.split(r"[｜|：:；;！!？?]", clean_title[:30])[0]
            clean_title = (cut if len(cut) >= 8 else clean_title[:30]).strip()
        meta = {**data, "title": clean_title or (data.get("title") or sk).strip()}
        body = await refine(client, tpl, meta, raw)
        fm = {"title": meta["title"], "source_key": sk, "source_url": meta["url"], "author": meta["author"], "platform": meta["platform"],
              "tags": [] if body else ["待整理"], "captured_at": datetime.now().astimezone().isoformat(timespec="seconds")}
        md = out / f"{re.sub(r'[^a-zA-Z0-9._-]', '_', sk)}.md"
        # 提炼成功：正文已含润色转录折叠块；失败：原文兜底
        detail = "" if body else f"\n\n<details><summary>原文摘录</summary>\n\n{raw}\n\n</details>"
        md.write_text(f"---\n{yaml.safe_dump(fm, allow_unicode=True, sort_keys=False).strip()}\n---\n\n# {meta['title']}\n\n"
                      f"{body or '（仅保留原文，待人工整理。）'}{detail}\n", encoding="utf-8")
        if os.getenv("SIYUAN_TOKEN", "").strip() and PUSH_MODULE.exists():
            try:
                from siyuan_push import push_markdown
                push_markdown(str(md), sub_dir)
            except Exception as e:
                print(f"[warn] 思源推送失败 {md.name}：{e}", file=sys.stderr)
        return "done" if body else "fallback"


async def run(urls: list[str], out: Path, tpl_name: str, concurrency: int, sub_dir: str = "") -> dict:
    out.mkdir(parents=True, exist_ok=True)
    tpl = p.read_text(encoding="utf-8") if (p := ROOT / "templates" / f"{tpl_name}.md").exists() else ""
    # 本地防重：扫描已落盘笔记 Frontmatter 里的 source_key
    heads = (md.read_text(encoding="utf-8", errors="ignore").split("\n---", 1)[0] for md in out.glob("*.md"))
    keys = {m.group(1).strip("'\"") for h in heads if (m := re.search(r"^source_key:\s*(\S+)", h, re.M))}
    sem = asyncio.Semaphore(max(1, concurrency))
    async with httpx.AsyncClient(headers=fetch.HEADERS, timeout=30) as client:
        results = await asyncio.gather(*(work(u, out, tpl, sem, client, keys, sub_dir) for u in urls))
    return {k: results.count(k) for k in ("done", "skipped", "fallback", "failed")}


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(description="批量并发采集链接并提炼成本地 Markdown")
    ap.add_argument("urls_file", help="每行一个链接，空行与 # 开头行忽略")
    ap.add_argument("--template", default="tutorial", choices=["tutorial", "analysis", "article"])
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--dir", default="", help="思源知识库目标目录，如 \"AI与项目开发\"；留空推根级")
    args = ap.parse_args()
    out = ROOT / Path(os.getenv("OUTPUT_DIR", "./notes"))
    urls = [s.strip() for s in Path(args.urls_file).read_text(encoding="utf-8-sig").splitlines()
            if s.strip() and not s.strip().startswith("#")]
    print(json.dumps(asyncio.run(run(urls, out, args.template, args.concurrency, args.dir)), ensure_ascii=False))


if __name__ == "__main__":
    main()
