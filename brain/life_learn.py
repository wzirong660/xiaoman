#!/usr/bin/env python3
"""自学习：把一件新经历（对话/事件）记成小满自己的生命记忆；不值得记则 skip。

只写 data/life/；不改硬事实；不写 DB/不发 QQ。
用法：python brain/life_learn.py --event "他今天说..." [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brain import life_memory as lm  # noqa: E402

PROMPT = Path(__file__).resolve().parent / "prompts" / "life_learn_v0.md"


def _parse(raw: str) -> dict:
    t = (raw or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("no json")
    return json.loads(t[a:b + 1])


def learn_event(event: str, doc: dict | None = None, dry_run: bool = False, out: str = "") -> dict:
    """返回 {skip, memory, doc_path?}；不直接改全局文件（dry_run 时不写）。"""
    d = doc or lm.load()
    try:
        os.environ.setdefault("XIAOMAN_API_TOKEN", (Path.home() / "dafeiyu/private/xiaoman-api-token.txt").read_text().strip())
    except Exception:
        pass
    from infrastructure.llm import chat
    user = (
        "【硬事实】\n" + json.dumps(lm.CANON, ensure_ascii=False)
        + "\n\n【已有记忆标题（避免重复）】\n" + json.dumps([m.get("title") for m in d.get("memories", [])], ensure_ascii=False)
        + "\n\n【今天发生的事】\n" + event.strip()
        + "\n\n判断值不值得记；值得就写一条新记忆（source=lived，chapter=now）；不值得就 skip。只输出 JSON。"
    )
    raw = chat([{"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
                {"role": "user", "content": user}], provider="deepseek-pro", max_tokens=900, temperature=0.7)
    r = _parse(raw)
    if r.get("skip") or not r.get("memory"):
        return {"skip": True, "why": r.get("why", ""), "memory": None}
    mem = dict(r["memory"])
    mem.setdefault("chapter", "now")
    mem.setdefault("year", "2026")
    mem.setdefault("age", "21")
    mem.setdefault("canon", "soft")
    mem.setdefault("confidence", 0.7)
    mem["source"] = "lived"
    base = "m-lived-" + datetime.date.today().strftime("%Y%m%d")
    existing = {m.get("id") for m in d.get("memories", [])}
    mid = base
    i = 2
    while mid in existing:
        mid = f"{base}-{i}"; i += 1
    mem["id"] = mid
    new_doc = lm.append_memory(d, mem)
    errs = lm.validate_history(new_doc)
    if errs:
        raise ValueError("; ".join(errs))
    if not dry_run:
        path = Path(out) if out else lm.HISTORY
        lm.save(new_doc, path)
    return {"skip": False, "why": "", "memory": mem, "version": new_doc.get("version"), "dry_run": dry_run}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", default="")
    ap.add_argument("--file", default="", help="事件文本文件")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    event = a.event or (Path(a.file).read_text(encoding="utf-8") if a.file else "")
    if not event.strip():
        raise SystemExit("需要 --event 或 --file")
    r = learn_event(event, dry_run=a.dry_run, out=a.out)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
