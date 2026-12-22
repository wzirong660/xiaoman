"""她的睡眠窗口（默认 23:30–07:30）、三种模式和睡眠记录（sleep_log）。

窗口可配，不用改代码：
    python manage.py set sleep_start 01:00
    python manage.py set sleep_end 08:30
也可以临时用环境变量 XIAOMAN_SLEEP_START / XIAOMAN_SLEEP_END 覆盖。

三种模式（XIAOMAN_SLEEP_MODE 或 manage.py set sleep_mode ...）：
  short（默认）夜里迷迷糊糊回一句就睡，不超过 10 个字
  quiet        不回；把他的话记下来，早上醒来用 care 任务回访
  off          不睡（夜猫子）

## 睡眠记录 sleep_log（事实来源，替代纯代理）

`energy.py` 的 `sleep_debt` 早先是从电量/消息/计划反推的代理；这里补“昨夜到底睡了几点、
几点醒、睡得怎样”的事实来源：
- `record_sleep(session?, day, bed, wake, quality, source)`：把一夜睡眠写进 state.sleep_log
  （最近 14 天；同一天重复写是合并/更新，不是追加）。
- `last_sleep(session?, now)`：读“昨夜”（`now` 当天早上醒来的那一觉）的记录；没有/还没醒/
  旧数据不匹配就返回 None，不拿前几天的旧记录冒充。
- `sleep_hours(bed, wake)`：由 bed/wake 算时长（小时，1 位小数）；缺/解析不了/明显不合理返回 None。
- `entry_wake_dt(entry)`：一条记录的醒来时刻，供 energy 算“醒了多久”。

约定：`day` 是**醒来那天**的日期。例如 2026-12-15 夜里睡、12-16 早上醒，记
`day="2026-12-16"`；这样 12-16 白天/晚上读到的“昨夜”都是同一条记录，12-17 不会拿它冒充。
未知就留空：没有记录时 `last_sleep()` 返回 None；bed/wake 缺失时 `sleep_hours()` 返回 None；
什么可记录信息都没有时 `record_sleep()` 返回 None，不写假数据。旧数据缺 key / 坏 JSON /
坏条目一律按没有记录处理，不崩。

论文只借方向，不做临床量表、不假装精确到分钟（见 docs/experiments/papers-simulation-2026-12-16.md）：
- Borbély, A. A. (1982). A two-process model of sleep regulation. Human Neurobiology, 1(3), 195–204.
  （PMID 7185792；早于 DOI 体系，无 DOI）——睡眠时点/强度由稳态与节律共同决定。
- Borbély, A. A., Daan, S., Wirz-Justice, A., & Deboer, T. (2016). The two-process model of sleep
  regulation: a reappraisal. Journal of Sleep Research, 25(2), 131–143. doi:10.1111/jsr.12371
- Van Dongen, H. P. A., Maislin, G., Mullington, J. M., & Dinges, D. F. (2003). The cumulative cost
  of additional wakefulness: dose-response effects on neurobehavioral functions and sleep physiology
  from chronic sleep restriction and total sleep deprivation. Sleep, 26(2), 117–126.
  doi:10.1093/sleep/26.2.117——缺觉是累积的，主观困倦会低估；所以这里记事实、由 energy 累计。
- Pilcher, J. J., Ginter, D. R., & Sadowsky, B. (1997). Sleep quality versus sleep quantity:
  relationships between sleep and measures of health, well-being and sleepiness in college students.
  Journal of Psychosomatic Research, 42(6), 583–596. doi:10.1016/S0022-3999(97)00004-4
  ——质量与数量都重要；所以 quality 单独记，不被时长吞掉。
- Monk, T. H. (2005). The post-lunch dip in performance. Clinics in Sports Medicine, 24(2), e15–e23.
  doi:10.1016/j.csm.2004.12.002——午后低谷；窗口/记录不把它说成“午饭必然导致”。
"""
from __future__ import annotations
import datetime
import json
import os
import re
import time

DEFAULT_START = (23, 30)
DEFAULT_END = (7, 30)

LOG_KEY = "sleep_log"
LOG_KEEP_DAYS = 14          # state.sleep_log 保留最近 14 天（按最新一条的日期往前数）
MORNING_CUT_H = 6           # 与 energy 一致：06:00 前还算“夜里”；只有 bed/quality 没 wake 时 06:00 后才当睡完
MAX_SLEEP_HOURS = 16.0      # 合理性上限：超过 16 小时算坏数据，不硬算
QUALITY_MAX = 40


def _state(key: str) -> str:
    try:
        from domain.memory import get_state
        return str(get_state("default").get(key) or "").strip()
    except Exception:
        return ""


def _hm(text: str, default: tuple[int, int]) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", (text or "").strip())
    if not m:
        return default
    h, mi = int(m.group(1)), int(m.group(2))
    return (h, mi) if 0 <= h < 24 and 0 <= mi < 60 else default


def window() -> tuple[tuple[int, int], tuple[int, int]]:
    start = os.environ.get("XIAOMAN_SLEEP_START") or _state("sleep_start")
    end = os.environ.get("XIAOMAN_SLEEP_END") or _state("sleep_end")
    return _hm(start, DEFAULT_START), _hm(end, DEFAULT_END)


def mode() -> str:
    """环境变量优先；其次看 state 里的 sleep_mode。"""
    m = (os.environ.get("XIAOMAN_SLEEP_MODE") or "").strip().lower()
    if not m:
        m = _state("sleep_mode").lower()
    return m if m in ("short", "quiet", "off") else "short"


def _minutes(hm):
    return hm[0] * 60 + hm[1]


def is_asleep(now: datetime.datetime | None = None) -> bool:
    if mode() == "off":
        return False
    start, end = window()
    if start == end:            # 配成一样就当没睡，避免"永远在睡"
        return False
    now = now or datetime.datetime.now()
    cur = _minutes((now.hour, now.minute))
    s, e = _minutes(start), _minutes(end)
    return cur >= s or cur < e if s > e else s <= cur < e


def wake_at(now: datetime.datetime | None = None) -> datetime.datetime:
    """下一次醒来的时间（今天或明天）。"""
    start, end = window()
    now = now or datetime.datetime.now()
    cur = _minutes((now.hour, now.minute))
    d = now.date()
    # 不管窗口跨不跨夜：还没到结束点就是今天醒，过了就是明天醒
    if cur >= _minutes(end):
        d += datetime.timedelta(days=1)
    return datetime.datetime.combine(d, datetime.time(*end))


def short_prompt() -> str:
    return ("\n[半夜]\n- 现在是半夜，你困得不行、迷迷糊糊的：回一句就睡，不超过 10 个字；"
            "不提问、不追问、不长篇，语气软绵绵的。")


# ---- sleep_log：真实昨夜睡眠的记录/读取 ----

def _sid(session) -> str:
    return str(session or "default").strip() or "default"


def _parse_hm(value) -> tuple[int, int] | None:
    """解析 'HH:MM'（也接受 'H:MM'、'HH:MM:SS'、ISO 时间）；解析不了返回 None。"""
    if isinstance(value, datetime.datetime):
        return (value.hour, value.minute)
    if isinstance(value, datetime.time):
        return (value.hour, value.minute)
    s = str(value or "").strip()
    if not s:
        return None
    m = re.search(r"(\d{1,2}):(\d{2})(?::\d{2})?", s)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return (h, mi) if 0 <= h < 24 and 0 <= mi < 60 else None


def _fmt_hm(hm) -> str | None:
    return f"{hm[0]:02d}:{hm[1]:02d}" if hm else None


def _as_day(value) -> datetime.date | None:
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    s = str(value or "").strip()[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None
    try:
        return datetime.date.fromisoformat(s)
    except Exception:
        return None


def _entry_hours(bed, wake) -> float | None:
    b, w = _parse_hm(bed), _parse_hm(wake)
    if b is None or w is None:
        return None
    bm, wm = b[0] * 60 + b[1], w[0] * 60 + w[1]
    delta = wm - bm
    if delta <= 0:
        delta += 1440            # 跨午夜：23:40 睡、07:20 醒
    if delta <= 0 or delta > MAX_SLEEP_HOURS * 60:
        return None
    return round(delta / 60.0, 1)


def sleep_hours(bed=None, wake=None, *, session=None, now=None, state=None) -> float | None:
    """睡觉时长（小时，1 位小数）；支持几种调用：

      sleep_hours("23:40", "07:20")        # 由 bed/wake 算（跨午夜自动 +24h）
      sleep_hours(entry)                   # 由一条 sleep_log 记录算
      sleep_hours(session="qq_1", now=dt)  # 读 sleep_log 里“same 昨夜”的时长
      sleep_hours("qq_1", dt)              # 同上（省略 session 关键字的写法）
    未知/解析不了/超过 MAX_SLEEP_HOURS 返回 None，不硬编一个数。
    """
    if session is not None:
        entry = last_sleep(session, now, state=state)
        return entry.get("hours") if isinstance(entry, dict) else None
    if isinstance(bed, dict):
        return _entry_hours(bed.get("bed"), bed.get("wake"))
    if isinstance(wake, datetime.datetime):
        entry = last_sleep(bed, wake, state=state)
        return entry.get("hours") if isinstance(entry, dict) else None
    if isinstance(wake, datetime.date):
        entry = last_sleep(bed, datetime.datetime.combine(wake, datetime.time(12, 0)), state=state)
        return entry.get("hours") if isinstance(entry, dict) else None
    if bed is not None and wake is None and _parse_hm(bed) is None and _as_day(bed) is None:
        entry = last_sleep(bed, now, state=state)
        return entry.get("hours") if isinstance(entry, dict) else None
    if bed is None and wake is None:
        return None
    return _entry_hours(bed, wake)


def entry_wake_dt(entry: dict | None) -> datetime.datetime | None:
    """一条 sleep_log 记录的醒来时刻（day 当天的 wake 时刻）；解析不了返回 None。"""
    if not isinstance(entry, dict):
        return None
    day = _as_day(entry.get("day"))
    hm = _parse_hm(entry.get("wake"))
    if day is None or hm is None:
        return None
    return datetime.datetime.combine(day, datetime.time(*hm))


def _norm_entry(raw, fallback_day=None) -> dict | None:
    """把一条记录规整成 {day, bed, wake, quality, source, hours, recorded_at}；坏条目返回 None。"""
    if not isinstance(raw, dict):
        return None
    day = _as_day(raw.get("day") or raw.get("date") or fallback_day)
    if day is None:
        return None
    bed = _fmt_hm(_parse_hm(raw.get("bed")))
    wake = _fmt_hm(_parse_hm(raw.get("wake")))
    quality = str(raw.get("quality") or "").strip()[:QUALITY_MAX]
    if bed is None and wake is None and not quality:
        return None
    out = {"day": day.isoformat(), "bed": bed, "wake": wake, "quality": quality,
           "source": str(raw.get("source") or "").strip()[:24] or "unknown",
           "hours": _entry_hours(bed, wake)}
    try:
        rec = float(raw.get("recorded_at") or 0.0)
    except Exception:
        rec = 0.0
    if rec > 0:
        out["recorded_at"] = round(rec, 3)
    return out


def _load_entries(session="default", state: dict | None = None) -> list[dict]:
    """读 state.sleep_log；缺 key / 坏 JSON / 旧格式 / 坏条目都不崩。"""
    if state is None:
        try:
            from domain.memory import get_state
            state = get_state(_sid(session)) or {}
        except Exception:
            state = {}
    raw = (state or {}).get(LOG_KEY) if isinstance(state, dict) else None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return []
    items = []
    if isinstance(raw, dict):          # 兼容 {day: {...}} 的旧/手写形状
        items = [dict(v, day=k) if isinstance(v, dict) else v for k, v in raw.items()]
    elif isinstance(raw, list):
        items = raw
    else:
        return []
    out = []
    for it in items:
        e = _norm_entry(it)
        if e:
            out.append(e)
    out.sort(key=lambda e: e["day"])
    return out


def _slim(entries: list[dict]) -> list[dict]:
    """同一天只留最后一条；按最新日期保留最近 LOG_KEEP_DAYS 天。"""
    by_day: dict[str, dict] = {}
    for e in entries or []:
        if isinstance(e, dict) and e.get("day"):
            by_day[str(e["day"])] = e
    days = sorted(by_day)
    if not days:
        return []
    newest = datetime.date.fromisoformat(days[-1])
    cutoff = newest - datetime.timedelta(days=LOG_KEEP_DAYS - 1)
    return [by_day[d] for d in days if datetime.date.fromisoformat(d) >= cutoff]


def _default_day(now: datetime.datetime) -> datetime.date:
    """不传 day 时按钟点推：晚上（>=12:00）记的是“今晚这一觉”，醒来算明天；白天记今天早上的。"""
    return now.date() + datetime.timedelta(days=1) if now.hour >= 12 else now.date()


def record_sleep(session="default", day=None, bed=None, wake=None, quality: str = "",
                 source: str = "manual") -> dict | None:
    """记录/更新一夜真实睡眠到 state.sleep_log（最近 14 天）；没有任何可记信息返回 None。

    用法（session 可省略）：
        record_sleep("qq_1", "2026-12-16", "23:40", "07:20", "睡得还行", "bedtime")
        record_sleep(day="2026-12-16", bed="23:40", wake="07:20", quality="睡得还行", source="nightly")
        record_sleep("2026-12-16", "23:40", "07:20", "睡得还行", "bedtime")   # 省略 session 的位置调用
    day = 醒来那天（12-15 夜睡、12-16 早醒 → day="2026-12-16"）；不传 day 时按现在的钟点推。
    同一天重复写是合并/更新（例如 bedtime 先记 bed、nightly 再补 wake/quality），不是追加。
    bed/wake 接受 'HH:MM'（也接受 ISO 时间）；解析不了当未知；显式 day 解析不了/没有可记信息
    一律返回 None、不写库，不假装有数据。
    """
    now = datetime.datetime.now()
    if isinstance(session, (datetime.date, datetime.datetime)) or _as_day(session) is not None:
        # 兼容省略 session 的位置调用 / 第一个参数传成 day
        if day is None:
            session, day = "default", session
        elif _as_day(day) is None:
            old_session, old_day, old_bed, old_wake, old_quality = session, day, bed, wake, quality
            session, day, bed, wake, quality, source = (
                "default", old_session, old_day, old_bed, old_wake, old_quality or source)
    sid = _sid(session)
    day_d = _as_day(day)
    if day is not None and day_d is None:
        return None
    if day_d is None:
        day_d = _default_day(now)
    bed_hm, wake_hm = _parse_hm(bed), _parse_hm(wake)
    q = str(quality or "").strip()[:QUALITY_MAX]
    if bed_hm is None and wake_hm is None and not q:
        return None
    src = str(source or "").strip()[:24] or "manual"
    try:
        entries = _load_entries(sid)
    except Exception:
        entries = []
    existing = next((e for e in entries if e.get("day") == day_d.isoformat()), None) or {}
    merged = {"day": day_d.isoformat(),
              "bed": _fmt_hm(bed_hm) if bed_hm else existing.get("bed"),
              "wake": _fmt_hm(wake_hm) if wake_hm else existing.get("wake"),
              "quality": q or existing.get("quality", ""),
              "source": src,
              "recorded_at": round(time.time(), 3)}
    merged["hours"] = _entry_hours(merged.get("bed"), merged.get("wake"))
    entries = [e for e in entries if e.get("day") != merged["day"]] + [merged]
    saved_list = _slim(entries)
    try:
        from domain.memory import set_state
        set_state(LOG_KEY, json.dumps(saved_list, ensure_ascii=False), session_id=sid)
    except Exception:
        return None
    return next((dict(e) for e in saved_list if e.get("day") == merged["day"]), None)


def last_sleep(session="default", now: datetime.datetime | None = None,
               state: dict | None = None) -> dict | None:
    """昨夜（`now` 当天早上醒来的那一觉）的真实记录；没有/还没醒/旧数据不匹配返回 None。

    day = 醒来那天：12-16 白天/晚上读到的是 day=2026-12-16 的记录；12-17 不会拿 12-16 的旧
    记录冒充“昨夜”。记录只有 bed/quality、还没写 wake 时，06:00 之后才当这一觉已结束。
    传 state 可复用调用方已读出的状态（energy._sleep_model 用，避免多查一次库）。
    session 可省略：last_sleep(now=dt) / last_sleep(dt)（省略 session 时按 default 会话）。
    """
    if now is None and isinstance(session, datetime.datetime):
        session, now = "default", session
    elif now is None and isinstance(session, datetime.date):
        session, now = "default", datetime.datetime.combine(session, datetime.time(12, 0))
    now = now or datetime.datetime.now()
    try:
        entries = _load_entries(_sid(session), state)
    except Exception:
        return None
    day = now.date().isoformat()
    entry = next((e for e in entries if e.get("day") == day), None)
    if entry is None:
        return None
    wake_dt = entry_wake_dt(entry)
    if wake_dt is not None:
        if wake_dt > now:        # 还没到醒来的点，不能假装昨晚已经睡完
            return None
        return dict(entry)
    if now.hour < MORNING_CUT_H:  # 还在夜里，wake 未知时先当没睡完
        return None
    return dict(entry)
