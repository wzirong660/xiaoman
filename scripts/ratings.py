#!/usr/bin/env python3
"""人工打分统计：她在 QQ 里问"像人吗？好/差"，你回好/差，这里汇总。

数据：~/dafeiyu/logs/ratings/YYYY-MM-DD.jsonl
用法：python scripts/ratings.py [--days 30] [--last 10]
"""
from __future__ import annotations
import argparse
import collections
import json
import os
import time
from pathlib import Path

DEFAULT = Path.home() / "dafeiyu/logs/ratings"


def d() -> Path:
    return Path(os.environ.get("XIAOMAN_RATINGS_DIR") or DEFAULT)


def load(days: int) -> list[dict]:
    out = []
    cutoff = time.time() - days * 86400
    if not d().exists():
        return out
    for p in sorted(d().glob("*.jsonl")):
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                x = json.loads(line)
            except Exception:
                continue
            if float(x.get("at", 0)) >= cutoff:
                out.append(x)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--last", type=int, default=0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rows = load(a.days)
    if a.last:
        for x in rows[-a.last:]:
            print(time.strftime("%m-%d %H:%M", time.localtime(float(x["at"]))),
                  x.get("verdict"), "|", (x.get("reply") or "")[:40].replace("\n", " "))
        return 0
    good = sum(1 for x in rows if x.get("verdict") == "good")
    bad = sum(1 for x in rows if x.get("verdict") == "bad")
    by_day = collections.Counter(time.strftime("%Y-%m-%d", time.localtime(float(x["at"]))) for x in rows)
    s = {"days": a.days, "total": len(rows), "good": good, "bad": bad,
         "good_rate": round(good / len(rows), 3) if rows else 0,
         "by_day": dict(by_day)}
    if a.json:
        print(json.dumps(s, ensure_ascii=False, indent=1))
    else:
        print(f"最近 {a.days} 天：{len(rows)} 条评价（好 {good} / 差 {bad}，好率 "
              f"{s['good_rate']*100:.0f}%）")
        print("按天：", dict(by_day))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
