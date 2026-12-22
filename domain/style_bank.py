"""语料卡检索：只取 safe 的 2 条，只教节奏，不提供事实。"""
from __future__ import annotations
import json
from pathlib import Path

CARDS = Path(__file__).resolve().parents[1] / "data/style-cards.curated.jsonl"
_cache = {}

def _stage(x):
    try: return int(x.get("stage", 1))
    except Exception: return 1

def _load():
    try:
        m = CARDS.stat().st_mtime
        if _cache.get("m") != m:
            rows = [json.loads(x) for x in CARDS.read_text(encoding="utf-8").splitlines() if x.strip()]
            _cache.update(m=m, rows=rows)
    except Exception:
        _cache.setdefault("rows", [])
    return _cache["rows"]

def pick(his: str, mode: str = "daily", stage: int = 1, limit: int = 2, randomize: bool = False):
    t = his or ""
    scene = {"emotional": "care", "planning": "plan", "daily": "daily"}.get(mode, "daily")
    if any(k in t for k in ("认识我吗","咋加上的","怎么加","认识一下","我们怎么认识")): scene = "confused"
    elif any(k in t for k in ("hello","嗨","在吗","早","晚安")): scene = "greeting"
    elif any(k in t for k in ("照片","见面","过去","来武汉","出来")): scene = "boundary"
    elif any(k in t for k in ("累","难受","烦","撑","心情","关心")): scene = "care"
    elif any(k in t for k in ("傻","笨","冷淡","嫌","烦不烦")): scene = "tease"
    elif any(k in t for k in ("明天","周末","有空","几点","课")): scene = "plan"
    rows = [x for x in _load() if x.get("usage") == "curated" and _stage(x) <= stage and x.get("scene") == scene]
    if not rows: return []
    def score(x):
        s = 0
        if x.get("scene") == scene: s += 5
        for k in ("累","难受","烦","冷淡","在干嘛","hello","晚安","照片","明天"):
            if k in t and k in x.get("his",""): s += 3
        return s
    rows.sort(key=lambda x: (-score(x), ord(x.get("id","0")[-1])))
    if randomize:
        import random
        top = rows[:max(limit * 3, limit)]
        picked = random.sample(top, min(limit, len(top)))
        picked.sort(key=lambda x: -score(x))
        return [(x["his"], x["her"]) for x in picked]
    return [(x["his"], x["her"]) for x in rows[:limit]]
