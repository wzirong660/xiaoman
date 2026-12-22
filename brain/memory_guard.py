"""防“背简历/堆旧事/每段年糕画画”的轻量检查。

不是硬拦截（真正判断靠盲评）；用于数据/盲评/回归里给信号：
- 普通聊天里一条回复出现 ≥3 个来路词 / 以“我小学/我小时候…”开头背履历 → flag；
- life QA 类问题允许出现相关记忆词，但要短、不列清单。
"""
from __future__ import annotations

import re

LIFE_TERMS = (
    "年糕", "小学", "马小跳", "草房子", "凉虾", "旧书店", "辣条", "冰棍", "烤肠", "画室", "艺考", "集训",
    "江边", "船笛", "外婆", "陈老师", "宿舍", "食堂", "高铁", "动车", "初中", "高中", "大学", "军训",
    "两百块", "葡萄", "小卖部", "QQ", "家庭群", "调色盘", "阳台",
)
RESUME_RE = re.compile(r"(我|从小|记得)?(小学|初中|高中|大学)(的时候|那会儿|时|在|读|喜欢|经常|总|被|有)")


def hit_terms(text: str) -> list[str]:
    t = str(text or "")
    return [w for w in dict.fromkeys(LIFE_TERMS) if w in t]


def analyze(text: str, *, allow_life: bool = False) -> dict:
    hits = hit_terms(text)
    flags = []
    if len(hits) >= 3:
        flags.append("堆旧事")
    if RESUME_RE.search(str(text or "")) and len(hits) >= 2:
        flags.append("背简历")
    if len(str(text or "")) > 120:
        flags.append("太长")
    if allow_life:
        flags = [f for f in flags if f not in ("堆旧事", "背简历")]
    return {"hits": hits, "n": len(hits), "flags": flags, "ok": not flags}


def batch(rows: list[dict], *, allow_life: bool = False) -> dict:
    flagged, total_hits, terms = [], 0, {}
    for r in rows:
        a = analyze(r.get("text", ""), allow_life=allow_life)
        total_hits += a["n"]
        for w in a["hits"]:
            terms[w] = terms.get(w, 0) + 1
        if a["flags"]:
            flagged.append({"id": r.get("id", ""), "flags": a["flags"], "hits": a["hits"], "text": r.get("text", "")[:80]})
    return {"n": len(rows), "flagged": len(flagged), "flag_rate": round(len(flagged) / max(1, len(rows)), 3),
            "avg_hits": round(total_hits / max(1, len(rows)), 2), "terms": terms, "rows": flagged}
