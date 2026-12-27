"""她的世界：固定课表、自己的安排、手头的事、想法。

V1 的做法是"日程是事实源，不能由模型临时编"。这里同样：
课表/安排/进度都从 data/world.json 和日期算出来，模型只负责怎么说。
"""
from __future__ import annotations
import datetime
import json
from pathlib import Path

R = Path(__file__).resolve().parents[1]
_SPEC = R / "data/world.json"
_cache: dict = {}

WEEKDAY = "一二三四五六日"


def _load() -> dict:
    try:
        m = _SPEC.stat().st_mtime
        if _cache.get("m") != m:
            _cache.update(m=m, data=json.loads(_SPEC.read_text(encoding="utf-8")))
    except Exception:
        _cache.setdefault("data", {})
    return _cache["data"]


def _hm(s: str) -> int:
    h, mi = s.split(":")
    return int(h) * 60 + int(mi)


def classes(now: datetime.datetime | None = None, day: datetime.date | None = None) -> list[list]:
    now = now or datetime.datetime.now()
    d = day or now.date()
    return list((_load().get("week") or {}).get(str(d.weekday()), []) or [])


def _period(table: list[list], now: datetime.datetime):
    cur = now.hour * 60 + now.minute
    for name, period, start, end in table:
        if _hm(start) <= cur < _hm(end):
            return name
    return ""


def vacation(day: datetime.date | None = None) -> dict:
    d = day or datetime.date.today()
    v = (_load().get("vacation") or {})
    if not isinstance(v, dict) or not v.get("break_start"):
        return {}
    iso = d.isoformat()
    phase = ""
    if iso < str(v.get("exam_start") or ""):
        phase = "pre"
    elif str(v.get("exam_start") or "") <= iso <= str(v.get("exam_end") or ""):
        phase = "exam"
    elif str(v.get("break_start") or "") <= iso <= str(v.get("break_end") or ""):
        phase = "break"
    return {**v, "phase": phase}


def now_doing(now: datetime.datetime | None = None) -> str:
    now = now or datetime.datetime.now()
    if vacation(now.date()).get("phase") == "break":
        h = now.hour
        if h < 9:
            return "寒假在宜昌家里，还没起"
        if h < 12:
            return "在宜昌家里，陪我妈买菜/收拾"
        if h < 14:
            return "在宜昌家里吃饭"
        if h < 18:
            return "在宜昌家里，可能出去转转"
        if h < 22:
            return "在宜昌家里追剧/打游戏"
        return "在宜昌家里刷手机"
    table = classes(now)
    p = _period(table, now)
    if p:
        return f"在上{p}课"
    cur = now.hour * 60 + now.minute
    if cur < 8 * 60:
        return "刚起或还在睡"
    if cur < 12 * 60:
        return "没课，在宿舍，慢慢收拾"
    if cur < 14 * 60:
        return "在食堂吃饭"
    if cur < 18 * 60:
        return "没课，在宿舍或出去转转"
    if cur < 22 * 60:
        return "在宿舍追剧/刷手机，或者出门走走"
    return "在宿舍刷手机"


def next_two(now: datetime.datetime | None = None) -> list[str]:
    now = now or datetime.datetime.now()
    table = classes(now)
    cur = now.hour * 60 + now.minute
    upcoming = [f"{period}的{name}（{start}）" for name, period, start, end in table if _hm(start) > cur]
    out = upcoming[:2]
    if not out:
        d = now.date()
        tomorrow = classes(day=d + datetime.timedelta(days=1))
        if tomorrow:
            out = [f"明天{t[1]}的{t[0]}" for t in tomorrow[:2]]
        else:
            out = ["晚上大概在宿舍，或者出去走走"]
    return out


def _rotate(items: list, key: str):
    return items[sum(ord(c) for c in key) % len(items)] if items else ""


def today_block(now: datetime.datetime | None = None, his: str = "", brief: bool = False,
                current_activity: str = "") -> str:
    now = now or datetime.datetime.now()
    data = _load()
    if not data:
        return ""
    wd = WEEKDAY[now.weekday()]
    table = classes(now)
    current = (current_activity or now_doing(now)).strip()
    if brief:
        lines = ["此刻：" + current + "。"]
        job = _rotate(data.get("ongoing") or [], now.date().isoformat())
        if job:
            lines.append(f"手头的事：{job['what']}（{job['until']}）。")
        return "\n".join("- " + x for x in lines)
    if table:
        course = "、".join(f"{t[1]}{t[0]}" for t in table)
        line = f"今天周{wd}，{course}。"
    else:
        line = f"今天周{wd}，没课。"
    plan = _rotate(data.get("own_plans") or [], now.date().isoformat() + his)
    lines = [line + (f"其余时间{plan}。" if plan else ""),
             f"此刻：{current}。"]
    nxt = next_two(now)
    if nxt:
        lines.append("接下来：" + "；".join(nxt) + "。")
    job = _rotate(data.get("ongoing") or [], now.date().isoformat())
    if job:
        lines.append(f"手头的事：{job['what']}（{job['until']}）。")
    lines.append("课表是事实：课名、时间、节数都不能改；记不清就说记不清。")
    return "\n".join("- " + x for x in lines)


def opinions_block(his: str = "") -> str:
    data = _load()
    ops = data.get("opinions") or {}
    if not ops:
        return ""
    out = []
    for key, words in (("钱", ("钱", "买", "贵")), ("家", ("家", "爸妈", "父母")),
                       ("以后", ("以后", "毕业", "将来", "未来")),
                       ("喜欢", ("喜欢", "爱好", "审美", "好看")),
                       ("工作", ("工作", "接单", "画什么"))):
        if any(w in (his or "") for w in words) and ops.get(key):
            out.append(_rotate(ops[key], his or key))
    if not out:
        return ""
    return "\n".join("- " + x for x in out[:2])


def inventory_block(his: str = "") -> str:
    """她的东西（物品仓库）：只有他聊到画材/钱/伞这些才提。"""
    data = _load()
    inv = data.get("inventory") or {}
    if not inv:
        return ""
    t = his or ""
    hits = []
    for name, text in inv.items():
        if name == "钱":
            words = ("钱", "买", "贵", "省")
        else:
            words = (name, "画材", "材料", "买")
        if any(w in t for w in words):
            hits.append(f"- {name}：{text}")
        if len(hits) >= 2:
            break
    return "\n".join(hits)


def sleep_times() -> tuple[str, str]:
    """身体参数（V1 是 body.json；这里跟 world 放一起，sleep.py 可读）。"""
    data = _load()
    body = data.get("body") or {}
    return body.get("bed", "23:30"), body.get("wake", "07:30")
