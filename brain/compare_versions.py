#!/usr/bin/env python3
"""跨版本盲评对比：v2/v3/v4/v4d/v4e/v4f/v5 的 old/brain/平、接住、边界、标注进度。"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import score_blind as sb  # noqa: E402

NAMES = {"v2": "2.0", "v3": "2.1", "v4": "2.2a", "v4d": "2.2d", "v4e": "2.2e", "v4f": "2.2f", "v4g": "2.2g-8", "v4h": "2.2g全", "v5": "2.2b/c嘴"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", default="v2,v3,v4,v4d,v4e,v4f,v4g,v4h,v5")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    rows = []
    for v in [x.strip() for x in a.dirs.split(",") if x.strip()]:
        d = ROOT / f"data/brain/blind_{v}"
        if not (d / "blind_15.json").exists():
            continue
        r = sb.summarize(d)
        s = r["summary"]
        rows.append({"ver": v, "name": NAMES.get(v, v), "done": r["done"], "total": r["total"], "ready": r["ready"],
                     "old_wins": r["old_wins"], "brain_wins": r["brain_wins"], "ties": r["ties"],
                     "caught": s["caught"], "boundary": s["boundary"]})
    if a.out:
        p = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        flag = "ready" if r["ready"] else f"{r['done']}/{r['total']}"
        print(f"{r['name']:9s} {flag:8s} old {r['old_wins']} / brain {r['brain_wins']} / tie {r['ties']} | caught {r['caught']} | boundary {r['boundary']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
