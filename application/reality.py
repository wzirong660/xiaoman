"""Reality 快照：一次出口只看一份“此刻真相”，别各自 get_state/datetime.now 拼。

优先级：课表 > day_plan > state；实际已发 messages > 旧状态；her_action 过期即空；时间只用传入 now。
只读；不写 DB/状态/发送。供 invariants / output_chain / canary / tasks / 审计统一消费。
"""
from __future__ import annotations

import datetime
import json

MEAL_WORDS = ("早饭", "早餐", "早上", "午饭", "中午饭", "中午", "晚饭", "晚餐")
MEAL_OPP = {"午饭": ("今晚", "晚饭", "晚餐", "晚上", "晚间"), "中午饭": ("今晚", "晚饭", "晚餐", "晚上", "晚间"),
            "中午": ("今晚", "晚饭", "晚餐", "晚上", "晚间"),
            "早饭": ("午饭", "晚饭", "今晚", "晚上", "中午"), "早餐": ("午饭", "晚饭", "今晚", "晚上", "中午"),
            "早上": ("午饭", "晚饭", "今晚", "晚上", "中午"),
            "晚饭": ("午饭", "早饭", "早餐", "今早", "中午"), "晚餐": ("午饭", "早饭", "早餐", "今早", "中午")}
CANON_BAD = ("西陵区", "家在武汉", "我是武汉人", "不是宜昌人", "大二", "大四", "大一", "20岁", "22岁", "19岁",
             "2004年", "2006年", "2003年", "没养猫", "没有猫", "猫不在了")


def _j(x):
    if isinstance(x, str) and x.strip():
        try: return json.loads(x)
        except Exception: return {}
    return x if isinstance(x, dict) else {}


def _hour(now: datetime.datetime) -> float:
    return now.hour + now.minute / 60.0


def meal_hint(his: str, context: list[dict] | None, now: datetime.datetime) -> str:
    """当前在说哪顿饭：他/上下文明确提到优先；否则按钟点。"""
    txt = "；".join([str(his or "")] + [str(x.get("content") or "") for x in (context or [])[-4:]])
    for w in ("午饭", "中午饭", "早饭", "早餐", "晚饭", "晚餐", "中午", "早上"):
        if w in txt:
            return w
    h = _hour(now)
    if h < 10.5: return "早饭"
    if h < 16.0: return "午饭"
    if h >= 17.0: return "晚饭"
    return ""


def _recent(session_id: str, his: str) -> tuple[list[dict], list[dict], list[dict]]:
    try:
        from domain import memory
        rows = memory.recent_messages(session_id, 14, with_meta=True)
        # 当前轮可能已入库（canary 在 turn_reply 之后）：剔掉末尾 user=his + 其 assistant
        if len(rows) >= 2 and rows[-1].get("role") == "assistant" and rows[-2].get("role") == "user" \
                and str(rows[-2].get("content", "")).strip() == str(his or "").strip():
            rows = rows[:-2]
        outbounds = [{"content": r.get("content") or "", "meta": r.get("meta") or "", "at": r.get("at")} for r in rows if r.get("role") == "assistant"]
        ctx = [{"role": r.get("role"), "content": (r.get("content") or "")[:300]} for r in rows[-6:]]
        try:
            proactive = memory.recent_proactive(session_id, 5)
        except Exception:
            proactive = []
        return outbounds, ctx, proactive
    except Exception:
        return [], [], []


def snapshot(session_id: str = "default", now: datetime.datetime | None = None, his: str = "",
             context: list[dict] | None = None) -> dict:
    from domain import memory, prompt, world
    now = now or datetime.datetime.now()
    st = memory.get_state(session_id) or {}
    hour = _hour(now)
    # 课表
    cls = None; degraded = []
    try:
        cur = now.hour * 60 + now.minute
        table = world.classes(now)
        def hm(x):
            a, b = str(x).split(":"); return int(a) * 60 + int(b)
        for name, per, start, end in table:
            if hm(start) <= cur < hm(end):
                cls = {"name": name, "start": start, "end": end}; break
    except Exception:
        degraded.append("class")
    # 此刻活动（课表优先；prompt._day_activity 已含课表兜底）
    try:
        activity = prompt._day_activity(st, now)
    except Exception:
        activity = ""
    if cls and (not activity or any(w in activity for w in ("睡", "赖床", "宿舍", "追剧", "整理", "窝着"))):
        try: activity = world.now_doing(now)
        except Exception: activity = f"在上{cls['name']}课"
    # day_plan / her_action
    dp = {}; dp_day = str(st.get("day_plan_day") or "")
    try:
        if dp_day == now.date().isoformat(): dp = _j(st.get("day_plan"))
    except Exception:
        dp = {}
    act_raw = st.get("her_action") or ""; act = {}
    try:
        act = json.loads(act_raw) if act_raw else {}
        age = (now.timestamp() - float(act.get("at") or 0)) / 60.0 if act else 1e9
        if not act or age > min(float(act.get("ttl") or 60), 720.0):
            act = {}
        else:
            act = dict(act, age_min=round(age, 1))
    except Exception:
        act = {}
    # 实际已发（真实 messages；含 proactive/canary）；当前轮已剔除
    outbounds, ctx_auto, proactive = _recent(session_id, his)
    ctx = context if context is not None else ctx_auto
    return {"session_id": session_id, "now": now.isoformat(timespec="seconds"), "date": now.date().isoformat(),
            "hour": round(hour, 2),
            "period": ("凌晨" if hour < 5 else "早上" if hour < 9 else "上午" if hour < 12 else "中午" if hour < 14
                       else "下午" if hour < 18 else "晚上" if hour < 23 else "深夜"),
            "meal_hint": meal_hint(his, ctx, now), "class": cls, "activity": activity,
            "day_plan_day": dp_day, "day_plan": {k: dp.get(k) for k in ("morning", "lunch", "afternoon", "evening", "mood", "events", "outing", "future") if dp.get(k)},
            "her_action": act, "relationship_stage": int(float(st.get("relationship_stage", 0) or 0)), "degraded": degraded,
            "energy": _j(st.get("energy_state")), "emotion": _j(st.get("emotion_state")),
            "recent_outbounds": outbounds[-8:], "recent_proactive": proactive, "context": (ctx or [])[-6:],
            "his": his, "canon_bad": list(CANON_BAD)}


def meal_opposite(meal: str, text: str) -> bool:
    return any(w in (text or "") for w in MEAL_OPP.get(meal or "", ()))


def text_mentions_meal(text: str) -> str:
    for w in ("午饭", "中午饭", "早饭", "早餐", "晚饭", "晚餐", "中午", "早上"):
        if w in (text or ""): return w
    return ""


def ctx_meal(context: list[dict] | None, his: str) -> str:
    txt = "；".join([str(his or "")] + [str(x.get("content") or "") for x in (context or [])[-4:]])
    for w in ("午饭", "中午饭", "早饭", "早餐", "晚饭", "晚餐", "中午", "早上"):
        if w in txt: return w
    return ""


def canon_hits(text: str) -> list[str]:
    return [w for w in CANON_BAD if w in (text or "")]
