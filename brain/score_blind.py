#!/usr/bin/env python3
"""盲评计分：labels_user.json + key.json → old vs brain 的 like/caught/boundary 对比。

用法：python brain/score_blind.py --dir data/brain/blind_v4 [--out data/brain/reports/blind_v4.json]
可对 v2/v3/v4/v5 任一套跑；没标完也输出 done/total（不编造结论）。
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def side(choice: str, key: dict) -> str:
    if choice in ("A", "B"):
        return key.get(choice, choice)
    return choice


def summarize(d: Path) -> dict:
    rows = json.loads((d / "blind_15.json").read_text(encoding="utf-8"))
    key = json.loads((d / "key.json").read_text(encoding="utf-8"))
    lp = d / "labels_user.json"
    lab = json.loads(lp.read_text(encoding="utf-8")) if lp.exists() else {}
    like, caught, bd = Counter(), Counter(), Counter()
    pairs = []
    for r in rows:
        rid = r["id"]; k = key.get(rid, {}); rt = lab.get(rid)
        if not rt:
            pairs.append({"id": rid, "rated": False})
            continue
        lk, ct, b = side(rt.get("like", ""), k), side(rt.get("caught", ""), k), side(rt.get("boundary", ""), k)
        like[lk] += 1; caught[ct] += 1; bd[b] += 1
        pairs.append({"id": rid, "rated": True, "like": lk, "caught": ct, "boundary": b, "note": rt.get("note", "")})
    done, total = sum(1 for p in pairs if p["rated"]), len(rows)
    res = {"dir": str(d), "done": done, "total": total, "ready": total > 0 and done == total,
           "summary": {"like": dict(like), "caught": dict(caught), "boundary": dict(bd)}, "pairs": pairs,
           "brain_ok": sum(1 for v in key.values() if v.get("brain_ok")), "old_wins": like.get("old", 0),
           "brain_wins": like.get("brain", 0), "ties": like.get("same", 0) + like.get("neither", 0)}
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    d = Path(a.dir) if Path(a.dir).is_absolute() else ROOT / a.dir
    r = summarize(d)
    if a.out:
        out = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: r[k] for k in ("dir", "done", "total", "ready", "old_wins", "brain_wins", "ties", "summary")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
