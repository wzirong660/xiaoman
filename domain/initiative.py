"""主动开口：决定"今天要不要她先说话"。

不做的事：不在这里生成句子（句子要模型按人设写，放在 turn_service.initiative_text），
也不自己发消息（发送由 adapter 走 /api/pending + ack，和 care 一条路）。

约束（先写死，宁可少发）：
  - 23:00–07:30 不发
  - 只在四个窗口里发起：09:30–11:00、12:30–14:00、15:30–17:30、19:30–22:00
  - 每天最多三次（2026-12-11 用户再调高：可以多主动几次）
  - 他 3 小时内说过话就不发（不打扰正在聊的人；原来 6 小时→4 小时→3 小时）
  - 从没聊过的会话不发（不冷启动）
"""
from __future__ import annotations
import datetime
import json
import os
import random

from domain import tasks
from domain import memory
from domain import sleep

QUIET = ((23, 0), (7, 30))
WINDOWS = ((9, 30, 11, 0), (12, 30, 14, 0), (15, 30, 17, 30), (19, 30, 22, 0))
MIN_GAP_HOURS = 3
MAX_PER_DAY = 3
MAX_DELAY_MIN = 20          # 窗口内随机推迟，别每次都整点发


def _minutes(h: int, m: int) -> int:
    return h * 60 + m


def _in_quiet(now: datetime.datetime) -> bool:
    cur = _minutes(now.hour, now.minute)
    (qh, qm), (rh, rm) = QUIET
    start, end = _minutes(qh, qm), _minutes(rh, rm)
    return cur >= start or cur < end      # 跨零点


def _window(now: datetime.datetime):
    cur = _minutes(now.hour, now.minute)
    for sh, sm, eh, em in WINDOWS:
        if _minutes(sh, sm) <= cur < _minutes(eh, em):
            return (_minutes(sh, sm), _minutes(eh, em))
    return None


def plan(session_id: str, now: datetime.datetime | None = None, delay_min: float | None = None) -> dict:
    """要不要发起一次主动；要的话建一条 initiative 任务，返回 {"id","due"}。"""
    now = now or datetime.datetime.now()
    if _in_quiet(now):
        return {"skipped": "quiet"}
    win = _window(now)
    if not win:
        return {"skipped": "window"}
    left = win[1] - _minutes(now.hour, now.minute)
    if left < 5:
        return {"skipped": "window_closing"}
    max_per_day = int(os.environ.get("XIAOMAN_INITIATIVE_MAX_PER_DAY", MAX_PER_DAY))
    if tasks.count_today(session_id, "initiative", now.date().isoformat()) >= max_per_day:
        return {"skipped": "already"}
    try:
        if tasks.pending_tasks(session_id, kind="initiative"):
            return {"skipped": "pending"}       # 已有一条没发/没领，不再重复排（13:12 两条只隔 3 秒）
    except Exception:
        pass
    last = memory.last_message_at(session_id)
    if not last:
        return {"skipped": "no_history"}
    gap_h = (now.timestamp() - float(last)) / 3600.0
    min_gap = float(os.environ.get("XIAOMAN_INITIATIVE_GAP_HOURS", MIN_GAP_HOURS))
    if gap_h < min_gap:
        return {"skipped": "recent"}
    delay = min(float(delay_min) if delay_min is not None else random.uniform(0, MAX_DELAY_MIN), float(left))
    due = now + datetime.timedelta(minutes=delay)
    tid = tasks.add_task(session_id, "initiative", due.timestamp(),
                         {"reason": "window", "gap_hours": round(gap_h, 1)},
                         created_at=now.timestamp())
    return {"id": tid, "due": due.isoformat(timespec="minutes"), "delay_min": round(delay, 1)}


# ---- 睡前主动：她要去睡了，给他说一声（只在最近聊过、关系亲近时）----
BEDTIME_TEXTS = (
    "有点困了，我先睡啦。你也早点睡。",
    "眼皮打架了，我去躺了，明天再聊。",
    "我有点困了，先睡啦，晚安。",
)
BEDTIME_CLOSE = (
    "我困得不行了，先睡啦……你也早点睡，晚安。",
    "眼睛睁不开了，我先躺了。梦里见。",
)


def _bedtime_lead() -> int:
    try:
        return int(os.environ.get("XIAOMAN_BEDTIME_LEAD_MIN", "45"))
    except ValueError:
        return 45


GOODNIGHT = ("晚安", "睡了", "睡觉", "去睡", "先睡", "要睡", "困了去睡")


def cancel_bedtime(session_id: str) -> int:
    """取消还没发的睡前主动任务（他说了晚安/已经在聊睡，就不要再补一条）。"""
    n = 0
    try:
        for t in tasks.pending_tasks(session_id, kind="initiative"):
            payload = t.get("payload") or {}
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except Exception:
                    payload = {}
            if payload.get("reason") == "bedtime":
                n += 1 if tasks.cancel_task(t["id"], session_id) else 0
    except Exception:
        pass
    return n


def _his_goodnight(session_id: str) -> bool:
    try:
        msgs = memory.recent_messages(session_id, 6)
        users = [m.get("content") or "" for m in msgs if m.get("role") == "user"]
        return bool(users and any(w in users[-1] for w in GOODNIGHT))
    except Exception:
        return False


def plan_bedtime(session_id: str, now: datetime.datetime | None = None, delay_min: float | None = None) -> dict:
    """睡前一声：只在"最近 6 小时聊过 + 关系 stage>=2"时有概率发；事后不再发。"""
    now = now or datetime.datetime.now()
    if sleep.mode() == "off":
        return {"skipped": "sleep_off"}
    try:
        prob = float(os.environ.get("XIAOMAN_BEDTIME_PROB", "0.5"))
    except ValueError:
        prob = 0.5
    (sh, sm), _ = sleep.window()
    start = _minutes(sh, sm)
    cur = _minutes(now.hour, now.minute)
    lead = _bedtime_lead()
    if not (start - lead <= cur < start):
        return {"skipped": "not_bedtime"}
    st = memory.get_state(session_id)
    if st.get("last_bedtime_day") == now.date().isoformat():
        return {"skipped": "already"}
    if st.get("bedtime_suppressed_day") == now.date().isoformat() or _his_goodnight(session_id):
        return {"skipped": "he_said_goodnight"}
    last = memory.last_message_at(session_id)
    if not last or (now.timestamp() - float(last)) > 6 * 3600:
        return {"skipped": "no_recent_chat"}
    stage = int(float(memory.get_state(session_id).get("relationship_stage", 0) or 0))
    if stage < 2:
        return {"skipped": "not_close"}
    try:
        if random.random() > prob:
            return {"skipped": "chance"}
    except Exception:
        pass
    text = random.choice(BEDTIME_CLOSE if stage >= 3 else BEDTIME_TEXTS)
    delay = min(float(delay_min) if delay_min is not None else random.uniform(0, 10), float(max(1, start - cur)))
    due = now + datetime.timedelta(minutes=delay)
    tid = tasks.add_task(session_id, "initiative", due.timestamp(),
                         {"reason": "bedtime", "text": text},
                         created_at=now.timestamp())
    memory.set_state("last_bedtime_day", now.date().isoformat(), session_id=session_id)
    return {"id": tid, "due": due.isoformat(timespec="minutes"), "reason": "bedtime", "text": text}
