"""关系回调的发送侧：care 回访 / promise / initiative / dev 任务，统一在这里决定"发不发、发什么"。

这里只做编排，不生成人设长文（initiative 文案仍由 turn_service.initiative_text 生成）。
好处：HTTP 层不再自己拼"最近聊过就不发/过期不发/开关关掉"这些关系策略，
以后加"连续无回复上限"、回访重开，都只改这一处。
"""
from __future__ import annotations
import time

from application.turn_service import initiative_text
from domain import flags
from domain.care import care_text
from domain.memory import last_message_at
from domain.tasks import ack_task, claim_due, set_payload

DEFAULT_LEASE = 120
RECENT_ACTIVITY_SEC = 300      # 他刚聊过，别另开一句
STALE_INITIATIVE_SEC = 1800    # 主动任务过期太久就不发


def task_text(task: dict) -> str:
    """任务要发的文本（ack 端点也用它写回 messages）。"""
    if task.get("kind") == "care":
        return care_text(task)
    return (task.get("payload") or {}).get("text", "")


def collect_due_tasks(session_id: str, lease: int = DEFAULT_LEASE) -> list[dict]:
    """领取到点任务；不该发的当场 ack 掉，返回真正要发的列表。"""
    out: list[dict] = []
    for t in claim_due(session_id, lease=lease):
        payload = t.get("payload") or {}
        kind = t.get("kind")
        if kind == "care" and not flags.care_enabled():
            ack_task(t["id"], session_id, False, "care_disabled")
            continue
        if kind == "dev" and not flags.dev_enabled():
            ack_task(t["id"], session_id, False, "dev_disabled")
            continue
        if kind in ("initiative", "care"):
            try:
                from domain import cooling
                if cooling.active(session_id):
                    ack_task(t["id"], session_id, False, "cooling")
                    continue
            except Exception:
                pass
        if kind == "initiative":
            last = last_message_at(session_id)
            if last and time.time() - last < RECENT_ACTIVITY_SEC:
                ack_task(t["id"], session_id, False, "recent_activity")
                continue
            due = float(t.get("due_at") or 0)
            if due and time.time() - due > STALE_INITIATIVE_SEC:
                ack_task(t["id"], session_id, False, "stale")
                continue
        text = ""
        if kind == "care":
            text = care_text(t)
        elif kind == "initiative":
            text = payload.get("text", "")
            if not text:
                try:
                    text = initiative_text(session_id)
                except Exception:
                    text = ""
                if text:
                    try:
                        set_payload(t["id"], session_id, {**payload, "text": text})
                    except Exception:
                        pass
        else:
            text = payload.get("text", "")
        if text:
            try:
                from application import output_chain as _oc
                tk = "bedtime" if (kind == "initiative" and (payload or {}).get("reason") == "bedtime") else (
                    {"initiative": "proactive", "care": "care", "promise": "promise", "dev": "dev"}.get(kind, "task"))
                text2, vs, act = _oc.review(text, "", None, session_id, kind=tk, rewrite=None, fallback="")
                if act == "suppressed":
                    ack_task(t["id"], session_id, False, "invariant:" + _oc.codes(vs))
                    continue
                if text2:
                    text = text2
            except Exception:
                pass
        out.append({"id": t["id"], "kind": kind, "text": text,
                    "due_at": t.get("due_at", 0), "attempts": t.get("attempts", 0),
                    "lease_until": t.get("lease_until", 0)})
    return out
