"""她的生活细节：随口可以提的日常（来自成长记忆和旧资料）。

每轮最多给 2 条：先按他的话命中的触发词挑；没命中就按文本哈希轮换，
保证不会天天只讲同一件事，也不会把 20 条全塞给模型。
"""
from __future__ import annotations
import json
from pathlib import Path

R = Path(__file__).resolve().parents[1]
_SPEC = R / "data/her-life.jsonl"
_cache: dict = {}


def _load() -> list[dict]:
    try:
        m = _SPEC.stat().st_mtime
        if _cache.get("m") != m:
            rows = [json.loads(x) for x in _SPEC.read_text(encoding="utf-8").splitlines() if x.strip()]
            _cache.update(m=m, rows=rows)
    except Exception:
        _cache.setdefault("rows", [])
    return _cache["rows"]


def pick(text: str, limit: int = 2, fallback: bool = True) -> list[str]:
    rows = _load()
    if not rows:
        return []
    t = text or ""
    hit = [r["text"] for r in rows if any(k in t for k in (r.get("triggers") or []))]
    if len(hit) >= limit:
        return hit[:limit]
    if not fallback:
        return hit
    start = sum(ord(c) for c in t) % len(rows)
    out = list(hit)
    for i in range(len(rows)):
        cand = rows[(start + i) % len(rows)]["text"]
        if cand not in out:
            out.append(cand)
        if len(out) >= limit:
            break
    return out[:limit]
