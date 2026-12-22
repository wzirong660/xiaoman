#!/usr/bin/env python3
"""离线评估：关键词召回之后，让本地模型重排/判断相关事实，值不值得接进生产。

只读真实消息，不改库。输出 logs/eval/memory-rerank-*.md
用法（先起本地 27B）：
    XIAOMAN_OPENAI_BASE=http://127.0.0.1:8780/v1 \
    XIAOMAN_OPENAI_MODEL=$HOME/dafeiyu/models/Qwen3.8-27B-4bit \
    python scripts/memory_rerank_eval.py --limit 20
"""
from __future__ import annotations
import argparse
import datetime
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))

PROMPT = """你是记忆检索的排序员。给一条他说的话和若干候选事实（编号 0..N-1），
判断每条事实对"理解这句话/接这句话"的相关度，0-10 分。只输出 JSON：
{"scores":[0-10 整数，按编号顺序]}"""


def recent_user_msgs(db: Path, limit: int, days: int = 30) -> list[str]:
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).timestamp()
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT content FROM messages WHERE role='user' AND at>=? ORDER BY at",
                            (since,)).fetchall()
    finally:
        conn.close()
    out = []
    for (c,) in rows:
        c = (c or "").strip()
        if c and c not in out:
            out.append(c)
    return out[-limit:]


def parse_scores(text: str) -> list[int]:
    t = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    try:
        d = json.loads(t)
        return [int(x) for x in d.get("scores") or []]
    except Exception:
        m = re.search(r"\[[^\]]+\]", t)
        return [int(x) for x in re.findall(r"\d+", m.group(0))] if m else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--db", default=str(R / "lore.db"))
    a = ap.parse_args()
    from infrastructure.bootstrap import configure; configure()
    from infrastructure.llm import chat
    from domain import memory
    os_env = __import__("os").environ.get("XIAOMAN_OPENAI_MODEL", "")
    msgs = recent_user_msgs(Path(a.db), a.limit)
    print(f"评估 {len(msgs)} 条真实消息（本地模型 {os_env or '?'}）")
    rows, changed = [], 0
    for q in msgs:
        facts = memory.retrieve(q, limit=10)
        if len(facts) < 2:
            continue
        lines = [f"{i}. {f['name']}：{f['summary']} {f['detail'][:60]}" for i, f in enumerate(facts)]
        try:
            raw = chat([{"role": "system", "content": PROMPT},
                        {"role": "user", "content": f"他说：{q}\n\n候选事实：\n" + "\n".join(lines)}],
                       provider=__import__("os").environ.get("XIAOMAN_RERANK_PROVIDER", "openai"),
                       max_tokens=200, temperature=0)
            scores = parse_scores(raw)
            if len(scores) != len(facts):
                scores = []
        except Exception:
            scores = []
        top_kw = facts[0]["name"] if facts else ""
        top_llm = facts[scores.index(max(scores))]["name"] if scores else top_kw
        if scores and top_llm != top_kw:
            changed += 1
        rows.append({"q": q, "facts": facts, "scores": scores, "top_kw": top_kw, "top_llm": top_llm})
    EVAL = R / "logs/eval"; EVAL.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    (EVAL / f"memory-rerank-{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1),
                                                      encoding="utf-8")
    md = [f"# 记忆召回重排评估（{len(rows)} 条）", "",
          f"- 关键词 top1 ≠ 本地模型 top1：{changed}/{len(rows)}",
          f"- 平均候选数：{sum(len(r['facts']) for r in rows)/max(1,len(rows)):.1f}", ""]
    for r in rows:
        if r["scores"] and r["top_kw"] != r["top_llm"]:
            md += [f"## {r['q'][:30]}", f"- 关键词 top1：{r['top_kw']}", f"- 本地 top1：{r['top_llm']}", ""]
    (EVAL / f"memory-rerank-{stamp}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"完成：{changed}/{len(rows)} 条换了 top1；报告 logs/eval/memory-rerank-{stamp}.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
