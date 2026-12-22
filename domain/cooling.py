"""关系降温：他嫌她管太多/像老妈子时，她退半步，不辩解、不继续叮嘱、主动收一收。

不是永久降级；24 小时后自动恢复，或他说“没生气/逗你的/知道你是关心”提前解除。
依据（工程近似）：
- Gottman 的修复尝试（repair attempts）与连接请求（bids）：Gottman & Levenson (1992), "Marital processes
  predictive of later dissolution: behavior, physiology, and health", Journal of Personality and Social
  Psychology 63(2)；Gottman & Silver (1999), The Seven Principles for Making Marriage Work；
  Gottman & DeClaire (2001), The Relationship Cure。降温是暂时退开、不是惩罚；他递台阶
  （“没生气/逗你的/知道你是关心”）时接住，并记一次 repair attempt，下次别翻旧账。
- 依恋：Bowlby (1969/1982), Attachment and Loss, Vol. 1: Attachment；Ainsworth, Blehar, Waters & Wall
  (1978), Patterns of Attachment。短暂分开后能重新靠近，靠的是可接住的信号；所以 `clear()` 在降温仍生效时
  默认记一次修复尝试（`cooling_repair_attempts`），但 24 小时自动恢复的语义完全不变。
- 用户偏好“别当老妈子”：被嫌时先退半步，不辩解、不继续叮嘱；`clear()`/`start()`/`active()` 的时长与阶段语义不变。

记录：state.cooling_repair_attempts（累计修复尝试次数）、state.cooling_repairs（最近 5 次，含时间/原话/
当时是否在降温中）；`active()` 多带一个 repair_attempts 字段，其余字段不变。旧数据没有这两个 key 按 0/[] 处理。
"""
from __future__ import annotations
import json, time

PUSHBACK = ("老妈子", "管太多", "别管我", "别老管", "少管", "别念叨", "别操心", "你好烦", "烦不烦",
            "别烦我", "用不着你管", "关你什么事", "不用你管", "太啰嗦", "好啰嗦", "别一直说",
            "别念了", "别唠叨")
REPAIR = ("没生气", "没事", "逗你的", "知道你是关心", "别往心里去", "不是嫌你", "没说你", "好啦好啦")
CARE = ("吃饭", "吃了没", "吃了吗", "饿", "别饿", "早点睡", "别熬夜", "熬夜", "多穿", "喝水", "注意身体",
        "胃", "手抖", "操心", "担心你", "为你好", "别老", "又熬夜", "凉")
DEFEND = ("我这不是", "我是担心", "还不是因为", "我关心你", "为你好", "你怎么", "我不是", "我哪句")
COOL_SECONDS = 24 * 3600
REPAIR_LOG_LIMIT = 5


def is_pushback(his: str) -> bool:
    return any(w in (his or "") for w in PUSHBACK)


def is_repair(his: str) -> bool:
    return any(w in (his or "") for w in REPAIR)


def _count(st: dict, key: str) -> int:
    try:
        return int(float(st.get(key) or 0))
    except Exception:
        return 0


def _repair_log(st: dict) -> list[dict]:
    try:
        raw = st.get("cooling_repairs") or "[]"
        log = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        log = []
    if not isinstance(log, list):
        return []
    return [x for x in log if isinstance(x, dict)][-REPAIR_LOG_LIMIT:]


def _active(st: dict, now: float) -> dict:
    try:
        until = float(st.get("cooling_until") or 0)
    except Exception:
        until = 0.0
    if until <= now:
        return {}
    return {"until": until, "started": float(st.get("cooling_started") or 0),
            "count": _count(st, "cooling_count"),
            "reason": str(st.get("cooling_reason") or ""),
            "repair_attempts": _count(st, "cooling_repair_attempts")}


def start(session_id: str, now: float | None = None, reason: str = "") -> dict:
    from domain.memory import get_state, update_state
    now = now or time.time()
    st = get_state(session_id)
    try:
        count = int(float(st.get("cooling_count") or 0)) + 1
    except Exception:
        count = 1
    until = now + COOL_SECONDS
    update_state({"cooling_until": str(until), "cooling_started": str(now), "cooling_count": str(count),
                  "cooling_reason": (reason or "")[:40]}, session_id)
    return {"until": until, "count": count}


def record_repair(session_id: str, text: str = "", now: float | None = None,
                  source: str = "his", clear_cooling: bool = False) -> dict:
    """记一次修复尝试（Gottman repair attempt）；不改 24h 冷却时长，默认也不解除降温。"""
    from domain.memory import get_state, update_state
    now = now or time.time()
    st = get_state(session_id)
    was_active = bool(_active(st, now))
    attempts = _count(st, "cooling_repair_attempts") + 1
    entry = {"at": round(now, 3), "text": (text or "")[:40], "source": source, "while_active": was_active}
    log = (_repair_log(st) + [entry])[-REPAIR_LOG_LIMIT:]
    updates = {"cooling_repair_attempts": str(attempts),
               "cooling_repairs": json.dumps(log, ensure_ascii=False)}
    if clear_cooling:
        updates.update({"cooling_until": "0", "cooling_reason": ""})
    update_state(updates, session_id)
    return {"attempts": attempts, "while_active": was_active, "repair": entry}


def repair_stats(session_id: str) -> dict:
    """只读：累计修复尝试次数 + 最近几次（旧数据/坏数据按 0/[] 处理）。"""
    from domain.memory import get_state
    st = get_state(session_id)
    return {"attempts": _count(st, "cooling_repair_attempts"), "log": _repair_log(st)}


def clear(session_id: str, *, repair: bool | None = None, text: str = "",
          now: float | None = None) -> None:
    """提前解除降温。

    降温仍生效时默认记一次修复尝试（repair=None → 自动）；repair=False 可显式不记；
    只改 cooling_until/cooling_reason，不改 24h 自动恢复的语义。
    """
    from domain.memory import get_state, update_state
    now = now or time.time()
    st = get_state(session_id)
    was_active = bool(_active(st, now))
    record = was_active if repair is None else bool(repair)
    if record:
        record_repair(session_id, text=text, now=now, source="clear")
    update_state({"cooling_until": "0", "cooling_reason": ""}, session_id)


def active(session_id: str, now: float | None = None) -> dict:
    from domain.memory import get_state
    now = now or time.time()
    return _active(get_state(session_id), now)
