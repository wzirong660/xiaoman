#!/usr/bin/env python3
"""案例库：把审稿/闸门插过手的轮次整理成能读的 md，并做汇总。

数据源：`logs/cases/YYYY-MM-DD.jsonl`（turn_service 自动写，保留原稿和终稿）
用法：
    python scripts/cases.py digest [--date 2026-12-08]   # 生成/刷新当天 md
    python scripts/cases.py summary [--days 7]           # 汇总 top 问题 / 闸门原因
"""
from __future__ import annotations
import argparse
import collections
import datetime
import json
import os
from pathlib import Path

R = Path(__file__).resolve().parents[1]
CASES = Path(os.environ.get("XIAOMAN_CASES_DIR") or (R / "logs/cases"))


def _rows(days: int) -> list[dict]:
    out = []
    if not CASES.exists():
        return out
    cutoff = datetime.date.today() - datetime.timedelta(days=days - 1)
    for p in sorted(CASES.glob("*.jsonl")):
        try:
            day = datetime.date.fromisoformat(p.stem)
        except ValueError:
            continue
        if day < cutoff:
            continue
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def _md_cell(s: str, limit: int = 70) -> str:
    s = (s or "").replace("\n", " / ").replace("|", "｜").strip()
    return s[:limit] + ("…" if len(s) > limit else "")


def digest(day: str) -> Path:
    p = CASES / f"{day}.jsonl"
    rows = []
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    md = [f"# 案例 · {day}", ""]
    if not rows:
        md.append("这天没有被审稿/闸门改过的轮次。")
    else:
        md.append(f"共 {len(rows)} 条（原稿和终稿都保留）。")
        groups = collections.defaultdict(list)
        for r in rows:
            key = "闸门" if (r.get("gate") or {}).get("blocked") else (
                "、".join(str(i).split(":")[0] for i in (r.get("issues") or [])) or
                ("截断" if r.get("truncated") else ("模型错误" if r.get("model_error") else "其他")))
            groups[key].append(r)
        for key, items in sorted(groups.items(), key=lambda x: -len(x[1])):
            md += ["", f"## {key} × {len(items)}", "",
                   "| 他说 | 原稿 | 终稿 | 备注 |", "|---|---|---|---|"]
            for r in items:
                note = []
                if r.get("rewrite"):
                    note.append("审稿改写")
                if r.get("fallback"):
                    note.append("回退安全句")
                g = r.get("gate") or {}
                if g.get("blocked"):
                    note.append("闸门:" + (g.get("safety") or "guard"))
                if r.get("truncated"):
                    note.append("截断")
                if r.get("model_error"):
                    note.append("模型错误:" + str(r["model_error"]))
                md.append(f"| {_md_cell(r.get('his'))} | {_md_cell(r.get('raw'))} | "
                          f"{_md_cell(r.get('out'))} | {'、'.join(note) or '—'} |")
    out = CASES / f"{day}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    return out


def summary(days: int) -> dict:
    rows = _rows(days)
    issues = collections.Counter()
    safety = collections.Counter()
    guard = collections.Counter()
    for r in rows:
        for i in r.get("issues") or []:
            issues[str(i).split(":")[0]] += 1
        g = r.get("gate") or {}
        if g.get("blocked"):
            safety[(g.get("safety") or "guard")] += 1
        for x in g.get("guard") or []:
            guard[str(x).split(":")[0]] += 1
    return {
        "days": days,
        "cases": len(rows),
        "rewrites": sum(1 for r in rows if r.get("rewrite")),
        "fallbacks": sum(1 for r in rows if r.get("fallback")),
        "truncated": sum(1 for r in rows if r.get("truncated")),
        "model_error": sum(1 for r in rows if r.get("model_error")),
        "issues": dict(issues),
        "gate": dict(safety),
        "guard": dict(guard),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("digest"); p.add_argument("--date", default=datetime.date.today().isoformat())
    p = sub.add_parser("summary"); p.add_argument("--days", type=int, default=7)
    a = ap.parse_args()
    if a.cmd == "digest":
        print(digest(a.date))
    else:
        print(json.dumps(summary(a.days), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
