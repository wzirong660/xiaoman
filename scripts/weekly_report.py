#!/usr/bin/env python3
"""周报：把这一周的真实对话、审稿问题、P0 进度、备份状态汇总成一份 md。

用法：
    python scripts/weekly_report.py              # 本周
    python scripts/weekly_report.py --week 2026-W49
输出：logs/review/weekly/<年-W周>.md
"""
from __future__ import annotations
import argparse
import collections
import datetime
import json
import re
import sqlite3
from pathlib import Path

R = Path(__file__).resolve().parents[1]
DB = R / "lore.db"
OUT = R / "logs/review/weekly"
DAILY = R / "logs/review/daily"

P0_TARGET_ROUNDS = 70       # 累计 70 轮（7 天 × 10）
P0_TARGET_SCORED = 100      # 或累计 100 条标注


def week_bounds(day: datetime.date):
    start = day - datetime.timedelta(days=day.weekday())
    begin = datetime.datetime.combine(start, datetime.time.min)
    return begin, begin + datetime.timedelta(days=7)


def traces_for(start: float, end: float) -> list[dict]:
    out = []
    d = start
    while d < end:
        p = R / "traces" / f"{d.date().isoformat()}.jsonl"
        if p.exists():
            for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
        d += datetime.timedelta(days=1)
    return out


def collect(day: datetime.date, db: Path = DB) -> dict:
    start_dt, end_dt = week_bounds(day)
    start, end = start_dt.timestamp(), end_dt.timestamp()

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        week = conn.execute(
            "SELECT role,content,at,request_id,session_id FROM messages WHERE at>=? AND at<? ORDER BY at",
            (start, end)).fetchall()
        all_rows = conn.execute("SELECT role,at FROM messages ORDER BY at").fetchall()
    finally:
        conn.close()

    pairs, pending = 0, None
    for r in week:
        if r["role"] == "user":
            pending = r
        elif r["role"] == "assistant" and pending:
            pairs += 1
            pending = None
    total_pairs = sum(1 for r in all_rows if r["role"] == "assistant")

    tr = traces_for(start_dt, end_dt)
    issues = collections.Counter()
    safety = collections.Counter()
    guard = collections.Counter()
    rewrites = 0
    blocked = errors = 0
    cases = []
    for t in tr:
        rev = t.get("review") or {}
        for i in rev.get("issues") or []:
            issues[str(i).split(":")[0]] += 1
        gate = (t.get("review") or {}).get("gate") or t.get("gate") or {}
        if gate.get("blocked"):
            blocked += 1
            safety[str(gate.get("safety") or "guard")] += 1
        for x in (t.get("guard") or gate.get("guard") or []):
            guard[str(x).split(":")[0]] += 1
        if t.get("rewrite_adopted"):
            rewrites += 1
        if t.get("model_error"):
            errors += 1
        bad = (rev.get("issues") or []) or gate.get("blocked") or t.get("model_error")
        if bad and len(cases) < 3:
            cases.append({"his": (t.get("his") or "")[:40], "reply": (t.get("reply") or "")[:60],
                          "why": ", ".join(map(str, rev.get("issues") or [])) or
                                 ("gate" if gate.get("blocked") else t.get("model_error") or "")})

    return {
        "week": start_dt.isocalendar(),
        "range": (start_dt, end_dt - datetime.timedelta(days=1)),
        "his": sum(1 for r in week if r["role"] == "user"),
        "her": sum(1 for r in week if r["role"] == "assistant"),
        "pairs": pairs,
        "chars": [len(r["content"] or "") for r in week if r["role"] == "assistant"],
        "issues": dict(issues),
        "blocked": blocked,
        "safety": dict(safety),
        "guard": dict(guard),
        "rewrites": rewrites,
        "errors": errors,
        "cases": cases,
        "total_pairs": total_pairs,
        "scored": scored_count(),
    }


def scored_count() -> int:
    """从每日抽样 md 里数已经打分的行。"""
    n = 0
    for p in sorted(DAILY.glob("*.md")) if DAILY.exists() else []:
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 6 and re.fullmatch(r"[1-5]", cells[-1] or ""):
                n += 1
    return n


def render(d: dict) -> str:
    iso = d["week"]
    start, end = d["range"]
    avg = round(sum(d["chars"]) / len(d["chars"]), 1) if d["chars"] else 0
    lines = [
        f"# 本周报告 · {iso.year}-W{iso.week:02d}",
        "",
        f"**{start.date().isoformat()} → {end.date().isoformat()}**",
        "",
        "## 对话",
        "",
        f"- 本周 {d['pairs']} 轮（他 {d['his']} 句 / 她 {d['her']} 句），平均 {avg} 字",
        f"- 累计可打分轮数：**{d['total_pairs']} / {P0_TARGET_ROUNDS}**（P0 进度）",
        f"- 累计已标注：**{d['scored']} / {P0_TARGET_SCORED}**",
        "- P0 里程碑：累计轮数或标注数先到为准",
        "",
        "## 质量信号",
        "",
        f"- 审稿拦截：{sum(d['issues'].values())} 次" + (f"（{', '.join(f'{k}×{v}' for k, v in sorted(d['issues'].items(), key=lambda x: -x[1]))}）" if d["issues"] else ""),
        f"- 出站闸门：{d['blocked']} 次" + (f"（{', '.join(f'{k}×{v}' for k, v in d['safety'].items())}）" if d['safety'] else "") +
        f" · 审稿改写：{d['rewrites']} 次 · 模型错误：{d['errors']} 次",
        "",
    ]
    if d["cases"]:
        lines += ["## 本周最需要看的 3 条", "",
                  "| 他说 | 她回 | 问题 |", "|---|---|---|"]
        for c in d["cases"]:
            lines.append(f"| {c['his']} | {c['reply']} | {c['why']} |")
        lines.append("")
    else:
        lines += ["## 本周最需要看的 3 条", "", "这周没有记录到问题轮次（要么很稳，要么没数据）。", ""]
    lines += [
        "## 下周要做的",
        "",
        "- [ ] 看一遍 `logs/review/daily/` 本周的抽样，把没打分的补上",
        "- [ ] 有 case 的：`python scripts/cases.py digest` 看案例库，分类（语气/记忆/边界/功能）→ 修 → 回归",
        "- [ ] 检查 `./scripts/doctor.sh` 与备份是否正常",
        "",
        f"*生成：{datetime.datetime.now():%Y-%m-%d %H:%M} · 由 scripts/weekly_report.py 自动生成*",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", default="", help="形如 2026-W49，默认本周")
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    if a.week:
        y, w = a.week.split("-W")
        day = datetime.date.fromisocalendar(int(y), int(w), 1)
    else:
        day = datetime.date.today()
    d = collect(day, Path(a.db))
    md = render(d)
    out = Path(a.out) / f"{d['week'].year}-W{d['week'].week:02d}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(str(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
