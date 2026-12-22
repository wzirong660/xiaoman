"""校园连续剧情弧：把校园关系从"每天抽一张人物卡"升级成 3 天一条的连续小剧情。

数据在 data/world.json 的 `campus_arcs`：每条弧 3 天、3 个阶段（起头→推进→收尾），
5 条弧按日期循环。这里全是纯函数：按日期确定性算出"今天这条弧演到哪了"，
不写库、不读 state、不随机；同一天怎么调都一样，跨月/跨年按真实日期差推进。

轮换规则：以 2026-12-16 为第 0 天（第一条弧的第 1 天），按 `toordinal()` 的差值
每 3 天换下一条弧，5 条一轮（15 天）。把每条弧的 `days` 加起来做周期，所以
数据里改天数也能推进；缺 `days`/坏 `days` 按 3 天。

对外：
- for_day(day) / current(day) -> {id,title,person,stage,stage_text,day_index,days_left,arc_len}
- text(day) -> 一句给 prompt 的中文（带"这两天/昨天/今天"的连续感）
- stages(day) -> 当前弧按天的阶段文本（正常 3 条）
- next_arc(day) -> 下一条弧 {id,title,person,starts_in,starts_on}
- mood(day) / tags(day) -> 当前这天的轻情绪底色 / 标签
- arcs() -> 规范化后的全部弧（只读；每次返回新对象）
旧 world.json 没有 campus_arcs、或 campus_arcs 是坏数据时：返回 {} / "" / []，不抛异常。
"""
from __future__ import annotations
import datetime

_EPOCH = datetime.date(2026, 12, 16)   # 第 0 天：第一条弧（小唐的吹风机）第 1 天
_DEFAULT_DAYS = 3                      # 缺 days / days 坏掉时按 3 天算


def _as_day(day) -> datetime.date | None:
    """把 date/datetime/ISO 字符串/None 统一成 date；认不出的返回 None。"""
    if day is None:
        return datetime.date.today()
    if isinstance(day, datetime.datetime):
        return day.date()
    if isinstance(day, datetime.date):
        return day
    if isinstance(day, str):
        try:
            return datetime.date.fromisoformat(day.strip()[:10])
        except Exception:
            return None
    return None


def _raw() -> dict:
    """读 world.json（走 world._load，带 mtime 缓存）；读不到/坏数据当空。"""
    try:
        from domain import world
        data = world._load()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _text(raw) -> str:
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return str(raw)
    return ""


def _str_list(raw) -> list[str]:
    if isinstance(raw, str):
        return [raw.strip()] if raw.strip() else []
    if not isinstance(raw, (list, tuple)):
        return []
    return [x.strip() for x in raw if isinstance(x, str) and x.strip()]


def _norm_stages(raw) -> list[str]:
    if not isinstance(raw, (list, tuple)):
        return []
    return [x.strip() for x in raw if isinstance(x, str) and x.strip()]


def _norm_days(raw) -> int:
    if isinstance(raw, bool):
        return _DEFAULT_DAYS
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return _DEFAULT_DAYS
    return n if n >= 1 else _DEFAULT_DAYS


def _arcs() -> list[dict]:
    """读 campus_arcs 并规范化：坏条目跳过，缺的字段用安全默认值补。"""
    items = _raw().get("campus_arcs")
    if not isinstance(items, list):
        return []
    out = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        stages = _norm_stages(item.get("stages"))
        if not stages:
            continue
        out.append({
            "id": _text(item.get("id")) or f"arc_{i}",
            "title": _text(item.get("title")) or "校园里的事",
            "person": _text(item.get("person")),
            "days": _norm_days(item.get("days")),
            "stages": stages,
            "mood": _str_list(item.get("mood")),
            "tags": _str_list(item.get("tags")),
        })
    return out


def _locate(day) -> tuple[list[dict], int, int, int] | None:
    """定位某天：返回 (弧列表, 当前弧下标, 弧内第几天, 距下一条弧还有几天)；无数据 None。"""
    d = _as_day(day)
    arcs = _arcs()
    if d is None or not arcs:
        return None
    span = sum(a["days"] for a in arcs)
    if span <= 0:
        return None
    pos = (d.toordinal() - _EPOCH.toordinal()) % span
    acc = 0
    for i, a in enumerate(arcs):
        if pos < acc + a["days"]:
            day_index = pos - acc
            next_pos = (acc + a["days"]) % span
            starts_in = ((next_pos - pos) % span) or span
            return arcs, i, day_index, starts_in
        acc += a["days"]
    return None


def for_day(day=None) -> dict:
    """某天的校园弧：{id,title,person,stage,stage_text,day_index,days_left,arc_len}；无数据 {}。"""
    hit = _locate(day)
    if not hit:
        return {}
    arcs, idx, day_index, _ = hit
    a = arcs[idx]
    stage_text = a["stages"][min(day_index, len(a["stages"]) - 1)]
    return {
        "id": a["id"],
        "title": a["title"],
        "person": a["person"],
        "stage": day_index,
        "stage_text": stage_text,
        "day_index": day_index,
        "days_left": max(0, a["days"] - day_index - 1),
        "arc_len": a["days"],
    }


def current(day=None) -> dict:
    """for_day 的别名（"当前这条弧"）。"""
    return for_day(day)


def text(day=None) -> str:
    """给 prompt 的一句话：带"这两天/昨天/今天"的连续感；没有弧返回 ""。"""
    info = for_day(day)
    if not info or not info["stage_text"]:
        return ""
    person = info["person"]
    head = info["title"] if (not person or person in info["title"]) else f"{info['title']}·{person}"
    stage_text = info["stage_text"]
    if info["stage"] <= 0:
        return f"这两天校园里刚起头的事（{head}）：{stage_text}"
    if info["stage"] == 1:
        return f"昨天那件事今天接着来（{head}）：{stage_text}"
    return f"前两天那件事今天有下文了（{head}）：{stage_text}"


def stages(day=None) -> list[str]:
    """当前这条弧按天的阶段文本（正常 3 条；days 和 stages 数量不一致时补齐/截断）；没有弧 []。"""
    hit = _locate(day)
    if not hit:
        return []
    arcs, idx, _, _ = hit
    a = arcs[idx]
    out = list(a["stages"][:a["days"]])
    while len(out) < a["days"]:
        out.append(a["stages"][-1])
    return out


def next_arc(day=None) -> dict:
    """下一条弧（换弧提示）：{id,title,person,starts_in,starts_on}；没有弧返回 {}。"""
    hit = _locate(day)
    if not hit:
        return {}
    arcs, idx, _, starts_in = hit
    d = _as_day(day)
    a = arcs[(idx + 1) % len(arcs)]
    return {
        "id": a["id"],
        "title": a["title"],
        "person": a["person"],
        "starts_in": starts_in,
        "starts_on": (d + datetime.timedelta(days=starts_in)).isoformat() if d else "",
    }


def mood(day=None) -> str:
    """当前这天的轻情绪底色（一句话；只当底色，不进数值）；没有返回 ""。"""
    hit = _locate(day)
    if not hit:
        return ""
    arcs, idx, day_index, _ = hit
    ms = arcs[idx]["mood"]
    return ms[min(day_index, len(ms) - 1)] if ms else ""


def tags(day=None) -> list[str]:
    """当前这条弧的标签（如 roommate/study/friend/teacher）；没有返回 []。"""
    hit = _locate(day)
    if not hit:
        return []
    arcs, idx, _, _ = hit
    return list(arcs[idx]["tags"])


def arcs() -> list[dict]:
    """规范化后的全部弧（id/title/person/days/stages/mood/tags）；给测试/接入用，每次返回新对象。"""
    return _arcs()
