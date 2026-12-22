#!/usr/bin/env python3
"""每日抽样：把当天的真实对话抽成一张可打分的表。

P0 的标准是"像人"，但以前聊完什么都不留。这个脚本每天把
「他说 → 她回 → 审稿问题」落成 markdown，周末翻一遍就知道哪类问题在反复出现。

用法：
  python scripts/daily_sample.py                 # 今天
  python scripts/daily_sample.py --date 2026-12-07
  python scripts/daily_sample.py --session qq_123 --db 项目/lore.db
输出：logs/review/daily/<日期>.md
"""
from __future__ import annotations
import argparse
import collections
import datetime
import json
import sqlite3
from pathlib import Path

R = Path(__file__).resolve().parents[1]
DEFAULT_DB = R / "lore.db"
OUT_DIR = R / "logs/review/daily"


def _bounds(day: str):
    d = datetime.date.fromisoformat(day)
    start = datetime.datetime.combine(d, datetime.time.min).timestamp()
    return start, start + 86400


def _trace_map(day: str) -> dict:
    """request_id → 那一轮的审稿/闸门信息（trace 不存在就当没有）。"""
    p = R / "traces" / f"{day}.jsonl"
    out = {}
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            d = json.loads(line)
        except Exception:
            continue
        rid = d.get("request_id") or ""
        if rid:
            out[rid] = d
    return out


def collect(day: str, db_path: Path = DEFAULT_DB, session: str = "") -> dict:
    start, end = _bounds(day)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        sql = ("SELECT id,session_id,role,content,at,request_id FROM messages "
               "WHERE at>=? AND at<? " + ("AND session_id=? " if session else "") +
               "ORDER BY at,id")
        args = (start, end, session) if session else (start, end)
        rows = conn.execute(sql, args).fetchall()
    finally:
        conn.close()

    traces = _trace_map(day)
    pairs = []
    pending = {}                     # session_id → (user_row)
    for r in rows:
        if r["role"] == "user":
            pending[r["session_id"]] = r
        elif r["role"] == "assistant":
            u = pending.pop(r["session_id"], None)
            tr = traces.get(r["request_id"] or "") or {}
            pairs.append({
                "time": datetime.datetime.fromtimestamp(float(r["at"])).strftime("%H:%M"),
                "session_id": r["session_id"],
                "his": u["content"] if u else "",
                "reply": r["content"] or "",
                "issues": (tr.get("review") or {}).get("issues") or [],
                "blocked": bool((tr.get("gate") or {}).get("blocked")),
                "model_error": tr.get("model_error") or "",
                "truncated": bool(tr.get("truncated")),
            })

    issues = collections.Counter(i for p in pairs for i in p["issues"])
    summary = {
        "pairs": len(pairs),
        "his": sum(1 for r in rows if r["role"] == "user"),
        "her": sum(1 for r in rows if r["role"] == "assistant"),
        "avg_chars": round(sum(len(p["reply"]) for p in pairs) / len(pairs), 1) if pairs else 0,
        "blocked": sum(1 for p in pairs if p["blocked"]),
        "model_error": sum(1 for p in pairs if p["model_error"]),
        "truncated": sum(1 for p in pairs if p["truncated"]),
        "issues": dict(issues),
    }
    return {"day": day, "rows": pairs, "summary": summary}


def _cell(s: str, limit: int = 80) -> str:
    s = (s or "").replace("\n", " / ").replace("|", "｜").strip()
    return s[:limit] + ("…" if len(s) > limit else "")


def render(d: dict) -> str:
    s = d["summary"]
    head = (f"# 每日抽样 · {d['day']}\n\n"
            f"共 {s['pairs']} 轮 · 他 {s['his']} 句 / 她 {s['her']} 句 · "
            f"平均 {s['avg_chars']} 字 · 模型错 {s['model_error']} · "
            f"闸门 {s['blocked']} · 截断 {s['truncated']}\n\n")
    if not d["rows"]:
        return head + "今天没有对话。\n"
    lines = [head,
             "打分口径见 `docs/10-像人验收.md`：接话 / 语气 / 情绪 / 自我 / 记忆，5 分制。\n",
             "| 时间 | 他说 | 她回 | 字 | 审稿 | 分 |",
             "|---|---|---|---|---|---|"]
    for p in d["rows"]:
        iss = "、".join(p["issues"]) or "—"
        if p["blocked"]:
            iss += "（闸门）"
        lines.append(f"| {p['time']} | {_cell(p['his'])} | {_cell(p['reply'])} | "
                     f"{len(p['reply'])} | {iss} |  |")
    lines.append("")
    if s["issues"]:
        lines.append("## 审稿问题分布\n")
        for k, v in sorted(s["issues"].items(), key=lambda x: -x[1]):
            lines.append(f"- {k} × {v}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--session", default="")
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--stdout", action="store_true", help="只打印，不写文件")
    a = ap.parse_args()

    d = collect(a.date, Path(a.db), a.session)
    md = render(d)
    if a.stdout:
        print(md)
        return 0
    if not d["rows"]:
        print(f"{a.date} 没有对话，跳过")
        return 0
    out = Path(a.out) / f"{a.date}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(str(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
