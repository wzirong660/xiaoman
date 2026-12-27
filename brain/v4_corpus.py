#!/usr/bin/env python3
"""V4 语料库：小说摘录（人物/心理/场景）+ 论文（接地）+ 经典理论；查询/校验/风格参考。

边界：
- 小说摘录仅作**风格参考**（具体细节/动作神态/环境映情绪/潜台词），不照抄、不整段入训练/上线；
- 论文只存题录+摘要+落地用法；不转载付费全文；引用请带 DOI/URL；
- 本模块只读 data/v4_corpus/，不碰生产/DB/QQ/canary，不改 V4 线上行为。
用法：python brain/v4_corpus.py validate | search "关键词" | style psychology
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/v4_corpus"
NOVELS = BASE / "novels/excerpts.jsonl"
PAPERS = BASE / "papers/papers.jsonl"
CLASSICS = BASE / "papers/classics.jsonl"
CATS = ("character", "psychology", "scene")


def _load(p: Path) -> list[dict]:
    out = []
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def load_all() -> dict:
    return {"novels": _load(NOVELS), "papers": _load(PAPERS), "classics": _load(CLASSICS)}


def validate() -> list[str]:
    errs = []
    d = load_all()
    if not d["novels"]:
        errs.append("novels empty")
    if not d["papers"]:
        errs.append("papers empty")
    seen = set()
    for r in d["novels"]:
        for k in ("id", "work", "author", "year", "category", "excerpt", "source", "license"):
            if not r.get(k):
                errs.append(f"novel {r.get('id')} missing {k}")
        if r.get("category") not in CATS:
            errs.append(f"novel {r.get('id')} bad category {r.get('category')}")
        if not (60 <= len(r.get("excerpt") or "") <= 350):
            errs.append(f"novel {r.get('id')} excerpt len {len(r.get('excerpt') or '')}")
        if r.get("source", "").find("wikisource.org") < 0:
            errs.append(f"novel {r.get('id')} source not wikisource")
        if "公版" not in (r.get("license") or ""):
            errs.append(f"novel {r.get('id')} license not public-domain note")
        h = (r.get("excerpt") or "")[:60]
        if h in seen:
            errs.append(f"novel {r.get('id')} duplicate excerpt")
        seen.add(h)
    if d["novels"]:
        c = Counter(r["category"] for r in d["novels"])
        for cat in CATS:
            if c.get(cat, 0) < 10:
                errs.append(f"novel category {cat} too few: {c.get(cat,0)}")
    seen_p = set()
    for r in d["papers"]:
        for k in ("id", "title", "year", "topic", "v4_use", "abstract"):
            if not r.get(k):
                errs.append(f"paper {r.get('id')} missing {k}")
        if r.get("id") in seen_p:
            errs.append(f"duplicate paper id {r.get('id')}")
        seen_p.add(r.get("id"))
        if len(r.get("abstract") or "") < 100:
            errs.append(f"paper {r.get('id')} abstract short")
        if not (str(r.get("doi") or "").startswith("10.") or str(r.get("url") or "").startswith("http")):
            errs.append(f"paper {r.get('id')} no doi/url")
        if "V4" not in (r.get("v4_use") or ""):
            errs.append(f"paper {r.get('id')} v4_use lacks V4")
    return errs


def _terms(q: str) -> list[str]:
    q = (q or "").strip().lower()
    ws = re.findall(r"[a-z0-9]{2,}", q)
    cjk = "".join(re.findall(r"[\u4e00-\u9fff]", q))
    grams = [cjk[i:i + 2] for i in range(max(0, len(cjk) - 1))] if cjk else []
    return list(dict.fromkeys(ws + grams))


def _score(q: str, text: str) -> int:
    t = (text or "").lower()
    return sum(t.count(w) for w in _terms(q))


def search_novels(q: str, category: str = "", k: int = 5) -> list[dict]:
    rows = load_all()["novels"]
    if category:
        rows = [r for r in rows if r["category"] == category]
    return sorted(rows, key=lambda r: (-_score(q, r.get("excerpt", "") + r.get("tags", []) if isinstance(r.get("tags"), str) else r.get("excerpt", "") + " ".join(r.get("tags") or [])), r["id"]))[:k] if q else rows[:k]


def search_papers(q: str, topic: str = "", k: int = 5) -> list[dict]:
    d = load_all(); rows = d["papers"] + d["classics"]
    if topic:
        rows = [r for r in rows if topic in (r.get("topic") or "")]
    return sorted(rows, key=lambda r: (-_score(q, " ".join([r.get("title", ""), r.get("abstract", ""), r.get("topic", ""), r.get("v4_use", "")])), r["id"]))[:k]


def style_reference(category: str, k: int = 3) -> list[dict]:
    """给下一版/写作参考的短摘录：带来源+许可+用法提醒；不直接拼进输出。"""
    rows = [r for r in load_all()["novels"] if r["category"] == category]
    return [{"id": r["id"], "author": r["author"], "work": r["work"], "excerpt": r["excerpt"],
             "technique": "风格参考：学具体细节/动作神态/环境映情绪/潜台词；不照抄原句、不复述人物情节"} for r in rows[:k]]


def stats() -> dict:
    d = load_all()
    return {"novels": len(d["novels"]), "novel_categories": dict(Counter(r["category"] for r in d["novels"])),
            "novel_authors": dict(Counter(r["author"] for r in d["novels"])),
            "papers": len(d["papers"]), "classics": len(d["classics"]),
            "paper_topics": dict(Counter(r["topic"] for r in d["papers"])),
            "with_abstract": sum(1 for r in d["papers"] if r.get("abstract"))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("validate"); sub.add_parser("stats")
    s = sub.add_parser("search"); s.add_argument("q"); s.add_argument("--category", default=""); s.add_argument("--k", type=int, default=5)
    st = sub.add_parser("style"); st.add_argument("category", choices=list(CATS)); st.add_argument("--k", type=int, default=3)
    a = ap.parse_args(argv)
    if a.cmd == "validate":
        errs = validate(); print(json.dumps({"ok": not errs, "errors": errs}, ensure_ascii=False)); return 0 if not errs else 1
    if a.cmd == "stats":
        print(json.dumps(stats(), ensure_ascii=False, indent=1)); return 0
    if a.cmd == "search":
        print(json.dumps({"novels": search_novels(a.q, a.category, a.k), "papers": search_papers(a.q, "", min(a.k, 3))}, ensure_ascii=False, indent=1)); return 0
    if a.cmd == "style":
        print(json.dumps(style_reference(a.category, a.k), ensure_ascii=False, indent=1)); return 0
    ap.print_help(); return 0


if __name__ == "__main__":
    raise SystemExit(main())
