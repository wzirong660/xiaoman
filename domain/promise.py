"""预约/提醒：他说"提醒我/记得/叫我"就记下来，到点主动说一句。

V1 的 promise + schedule 插件，压成 V3 的一个小模块：只做"到点提醒"，
不做每 30 分钟追进度（那会烦）。
"""
from __future__ import annotations
import datetime
import re

TRIGGERS = ("提醒我", "提醒一下我", "叫我", "喊我", "记得提醒", "你记得", "别忘了")
_PERIODS = (("明早", 8), ("明天早上", 8), ("明天上午", 9), ("明天中午", 12),
            ("明天下午", 14), ("明天晚上", 20), ("明晚", 20),
            ("今晚", 20), ("今天晚上", 20), ("后天", 9))

_CN = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7,
       "八": 8, "九": 9, "十": 10}


def _num(s: str) -> int | None:
    s = (s or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, _, b = s.partition("十")
        return (_CN.get(a, 1) if a else 1) * 10 + (_CN.get(b, 0) if b else 0)
    return _CN.get(s)


def _clock(text: str) -> tuple[int, int] | None:
    m = re.search(r"([0-9]{1,2}|[一二两三四五六七八九十]{1,2})\s*点\s*(半|[0-9]{1,2}\s*分)?", text or "")
    if not m:
        return None
    h = _num(m.group(1))
    if h is None or not 0 <= h <= 23:
        return None
    mi = 0
    if m.group(2):
        g = m.group(2).strip()
        mi = 30 if g == "半" else int(re.sub(r"\D", "", g) or 0)
        mi = min(mi, 59)
    return h, mi


def _day(text: str, now: datetime.datetime) -> datetime.date:
    if "后天" in text:
        return now.date() + datetime.timedelta(days=2)
    if any(w in text for w in ("明天", "明早", "明晚")):
        return now.date() + datetime.timedelta(days=1)
    return now.date()


def parse(text: str, now: datetime.datetime | None = None) -> datetime.datetime | None:
    """返回到点时间；没有明确时间就 None（宁可不记，也别乱提醒）。"""
    now = now or datetime.datetime.now()
    t = text or ""
    m = re.search(r"([0-9]{1,2})\s*分钟\s*后", t)
    if m:
        return now + datetime.timedelta(minutes=int(m.group(1)))
    m = re.search(r"([0-9]{1,2})\s*小时\s*后", t)
    if m:
        return now + datetime.timedelta(hours=int(m.group(1)))
    if "半小时后" in t:
        return now + datetime.timedelta(minutes=30)

    clock = _clock(t)
    if clock:
        h, mi = clock
        if h < 12 and any(w in t for w in ("下午", "晚上", "今晚", "明晚", "傍晚")):
            h += 12
        cand = datetime.datetime.combine(_day(t, now), datetime.time(h, mi))
        if cand <= now:
            cand += datetime.timedelta(days=1)
        return cand

    for word, h in _PERIODS:
        if word in t:
            return datetime.datetime.combine(_day(t, now), datetime.time(h, 0))
    return None


def is_request(t: str) -> bool:
    """只有"让我提醒"才算预约；"我记得/我记得你有课"这种陈述不记，免得乱发提醒。"""
    t = (t or "").strip()
    if not t:
        return False
    if any(w in t for w in ("提醒我", "提醒一下我", "叫我", "喊我")):
        return True
    return bool(re.search(r"你(记得|别忘了|别忘记)", t))


def maybe_schedule(his: str, session_id: str = "default", now: datetime.datetime | None = None) -> dict | None:
    t = (his or "").strip()
    if not t or not is_request(t):
        return None
    now = now or datetime.datetime.now()
    due = parse(t, now)
    if not due or due <= now:
        return None
    from domain.tasks import add_task
    quote = t[:60]
    text = f"到点了。你让我提醒你：{quote}"
    tid = add_task(session_id, "promise", due.timestamp(),
                   {"text": text, "quote": quote, "due": due.isoformat(timespec="minutes")},
                   created_at=now.timestamp())
    return {"id": tid, "due": due.isoformat(timespec="minutes"), "text": text}
