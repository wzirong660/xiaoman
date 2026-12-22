#!/usr/bin/env python3
"""成本统计：按天/模型/会话汇总 token 和估算费用。

数据来自 infrastructure/llm.py 的自动记录：logs/cost/YYYY-MM-DD.jsonl
价格表：data/prices.json（元/百万 token，可改）

用法：
    python scripts/cost.py                 # 最近 7 天
    python scripts/cost.py --days 1
    python scripts/cost.py --last 10       # 最近 10 次调用
"""
from __future__ import annotations
import argparse
import collections
import json
import os
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]


def cost_dir() -> Path:
    return Path(os.environ.get("XIAOMAN_COST_DIR") or (R / "logs/cost"))


def load(days: int) -> list[dict]:
    out = []
    cutoff = time.time() - days * 86400
    d = cost_dir()
    if not d.exists():
        return out
    for p in sorted(d.glob("*.jsonl")):
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                x = json.loads(line)
            except Exception:
                continue
            if float(x.get("at", 0)) >= cutoff:
                out.append(x)
    return out


def summary(days: int) -> dict:
    rows = load(days)
    by_model = collections.defaultdict(lambda: {"calls": 0, "in": 0, "out": 0, "cost": 0.0})
    by_day = collections.defaultdict(lambda: {"calls": 0, "cost": 0.0})
    by_session = collections.defaultdict(lambda: {"calls": 0, "cost": 0.0})
    for x in rows:
        m = x.get("model") or x.get("provider") or "?"
        b = by_model[m]
        b["calls"] += 1
        b["in"] += int(x.get("prompt_tokens") or 0)
        b["out"] += int(x.get("completion_tokens") or 0)
        b["cost"] += float(x.get("cost") or 0)
        day = time.strftime("%Y-%m-%d", time.localtime(float(x.get("at") or 0)))
        by_day[day]["calls"] += 1
        by_day[day]["cost"] += float(x.get("cost") or 0)
        sid = x.get("session_id") or "(none)"
        by_session[sid]["calls"] += 1
        by_session[sid]["cost"] += float(x.get("cost") or 0)
    return {"days": days, "calls": len(rows),
            "tokens_in": sum(v["in"] for v in by_model.values()),
            "tokens_out": sum(v["out"] for v in by_model.values()),
            "cost": round(sum(v["cost"] for v in by_model.values()), 4),
            "by_model": {k: {"calls": v["calls"], "in": v["in"], "out": v["out"], "cost": round(v["cost"], 4)}
                         for k, v in sorted(by_model.items(), key=lambda kv: -kv[1]["cost"])},
            "by_day": {k: {"calls": v["calls"], "cost": round(v["cost"], 4)} for k, v in sorted(by_day.items())},
            "by_session": {k: {"calls": v["calls"], "cost": round(v["cost"], 4)}
                           for k, v in sorted(by_session.items(), key=lambda kv: -kv[1]["calls"])[:8]}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--last", type=int, default=0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.last:
        for x in load(365)[-a.last:]:
            print(time.strftime("%m-%d %H:%M", time.localtime(float(x["at"]))),
                  x.get("model"), f"in={x.get('prompt_tokens')} out={x.get('completion_tokens')}",
                  f"¥{x.get('cost')}", x.get("session_id", ""), x.get("request_id", ""))
        return 0
    s = summary(a.days)
    if a.json:
        print(json.dumps(s, ensure_ascii=False, indent=1))
        return 0
    print(f"最近 {s['days']} 天：{s['calls']} 次调用 · {s['tokens_in']} in / {s['tokens_out']} out · 约 ¥{s['cost']}")
    print("\n按模型：")
    for name, v in s["by_model"].items():
        print(f"  {name:<28} {v['calls']:>5} 次  in {v['in']:>8}  out {v['out']:>7}  ¥{v['cost']:.4f}")
    if s["by_day"]:
        print("\n按天：")
        for day, v in s["by_day"].items():
            print(f"  {day}  {v['calls']:>4} 次  ¥{v['cost']:.4f}")
    if s["by_session"]:
        print("\n按会话（前 8）：")
        for sid, v in s["by_session"].items():
            print(f"  {sid:<24} {v['calls']:>4} 次  ¥{v['cost']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
