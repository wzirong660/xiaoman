"""第二天回访：只记中等重话；严重危机交给 safety 的确定性路径。"""
from __future__ import annotations
import datetime
from domain import tasks
from domain.safety import CRISIS_WORDS as SEVERE
from domain.tasks import add_task
from domain.flags import care_enabled

HEAVY = ("撑不住", "崩溃", "想哭", "没人需要", "很难受", "特别难受", "撑不下去", "心里空", "好孤独", "很孤独")


def _question(t): return any(x in t for x in ("吗", "？", "?", "怎么办", "为什么"))


def _day_bounds(day: str):
    d = datetime.date.fromisoformat(day)
    start = datetime.datetime.combine(d, datetime.time.min).timestamp()
    end = datetime.datetime.combine(d + datetime.timedelta(days=1), datetime.time.min).timestamp()
    return start, end


def _already(session_id: str, day: str) -> bool:
    return tasks.care_today(session_id, day)


def maybe_schedule(his: str, session_id: str, now: datetime.datetime | None = None) -> dict | None:
    if not care_enabled():
        return None
    t = (his or "").strip()
    if not t or _question(t): return None
    if any(x in t for x in SEVERE): return {"skipped": "severe"}
    if not any(x in t for x in HEAVY): return None
    now = now or datetime.datetime.now()
    day = now.date().isoformat()
    if _already(session_id, day): return None
    due = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), datetime.time(10, 0))
    tid = add_task(session_id, "care", due.timestamp(), {"quote": t[:40], "due": due.isoformat(timespec="minutes")}, created_at=now.timestamp())
    return {"id": tid, "due": due.isoformat(timespec="minutes"), "quote": t[:40]}


def care_text(task: dict) -> str:
    payload = task.get("payload") or {}
    q = (payload.get("quote") or "").strip()
    if payload.get("sleep"):
        return f"早。昨晚你发的「{q}」我看到了，后来实在困睡着了" if q else "早，昨晚我睡着了"
    return f"昨天你说「{q}」，今天好点没" if q else "昨天你说的那件事，今天好点没"
