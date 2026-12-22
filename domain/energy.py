"""她此刻的精力/无聊：把“拍脑袋曲线”换成可解释的双过程近似（Borbély 1982/2016）。

论文依据（真实文献；DOI 已核对）：
- Borbély, A. A. (1982). A two-process model of sleep regulation.
  Human Neurobiology, 1(3), 195–204.（PMID 7185792；该文早于 DOI 体系，无 DOI）
- Borbély, A. A., Daan, S., Wirz-Justice, A., & Deboer, T. (2016). The two-process model of sleep
  regulation: a reappraisal. Journal of Sleep Research, 25(2), 131–143. doi:10.1111/jsr.12371
- Van Dongen, H. P. A., Maislin, G., Mullington, J. M., & Dinges, D. F. (2003). The cumulative cost
  of additional wakefulness: dose-response effects on neurobehavioral functions and sleep physiology
  from chronic sleep restriction and total sleep deprivation. Sleep, 26(2), 117–126.
  doi:10.1093/sleep/26.2.117（缺觉是累积的、主观困倦会低估；对应睡眠债与残债）
- Pilcher, J. J., Ginter, D. R., & Sadowsky, B. (1997). Sleep quality versus sleep quantity:
  relationships between sleep and measures of health, well-being and sleepiness in college students.
  Journal of Psychosomatic Research, 42(6), 583–596. doi:10.1016/S0022-3999(97)00004-4
  （质量与数量都要看；对应 sleep_quality 单独记/折算）
- Monk, T. H. (2005). The post-lunch dip in performance. Clinics in Sports Medicine, 24(2), e15–e23.
  doi:10.1016/j.csm.2004.12.002（午后低谷；不要把低谷全归因于午饭）
- 睡眠债/恢复：按“昨晚实际睡了多久 vs 需要 8 小时”估，白天按半衰期逐步偿还；是工程近似，
  不做临床睡眠量表，也不假装精确到分钟。

模型（全部 0–100 的工程近似）：
    能量 = 昼夜节律(HOUR_ENERGY) - 餐后低谷 - 睡眠债惩罚 + 活动/上课/计划/考试(假期)压力
    - 昼夜节律 Process C：沿用按小时的 HOUR_ENERGY（上午高、午后低、夜里掉）；
    - 餐后低谷：13:00–15:30 再扣最多 6 点（午饭后困倦/节律低谷，双过程模型里 Process C 的低谷附近）；
    - 睡眠债 sleep_debt（0–100）：昨夜缺觉 + 低电量 + 今晚熬夜压力；能量惩罚 = sleep_debt*0.35；
      白天按 10 小时半衰期缓慢恢复，睡一觉后残债变轻，不是一觉清零；
    - 活动/上课/计划/考试压力：沿用原来的活动、in_class、day_plan.energy、假期 pre/exam 修正。
    证据来源（按优先级）：
      1) 事实：sleep.sleep_log 里“same 昨夜”（day=今天、已醒）的真实 bed/wake/quality；
         有就用真实时长/质量算缺觉，sleep_source="log"（sleep_source_kind="log"）；
      2) 代理：近期 energy_state / energy_history（current 时落盘）、消息时间（last_message_at）、
         当天计划与昨天日记里的“熬夜/没睡/失眠/通宵/早睡/睡到自然醒”等线索；
         没有 sleep_log 时保持原来的代理值，sleep_source 仍是 history/message/plan/legacy/state/
         normal/late_night（sleep_source_kind="proxy"），旧断言不变。
状态存 state.energy_state（快照）与 state.energy_history（近期采样，供睡眠债推断）；旧 API 不变：
energy.current / predict / day_level，_labels / _plan_for / _activity 也保持原签名。
不假装精确科学：用于“低精力允许歇着、熬夜次日掉电、午后低谷”这些行为，不用于诊断。
"""
from __future__ import annotations
import datetime, json

HOUR_ENERGY = {0: 30, 1: 26, 2: 22, 3: 20, 4: 20, 5: 22, 6: 30, 7: 45, 8: 62, 9: 72, 10: 70, 11: 62,
               12: 55, 13: 50, 14: 58, 15: 62, 16: 58, 17: 55, 18: 62, 19: 68, 20: 66, 21: 60, 22: 50, 23: 38}
HOUR_BOREDOM = {0: 20, 1: 20, 2: 20, 3: 20, 4: 20, 5: 20, 6: 20, 7: 15, 8: 20, 9: 48, 10: 55, 11: 52,
                12: 35, 13: 30, 14: 45, 15: 55, 16: 50, 17: 40, 18: 30, 19: 25, 20: 30, 21: 35, 22: 40, 23: 30}

# 睡眠模型常量（工程近似；改这些会影响能量数值范围与现有断言，慎动）
SLEEP_NEED_HOURS = 8.0          # 需要睡够的小时数
NORMAL_BED_MIN = 23 * 60 + 30   # 正常入睡 23:30（与 domain/sleep.py 默认窗口一致）
WAKE_MIN = 7 * 60 + 30          # 正常醒来 07:30
DAY_RECOVERY_HALF_LIFE = 10.0   # 白天（清醒时）睡眠债半衰期：10 小时
OVERNIGHT_RECOVERY = 0.8        # 睡一觉后仍留下的残债比例（不是一觉清零）
DEBT_PER_LOST_HOUR = 16.0       # 每缺 1 小时睡眠折算的睡眠债点数
SLEEP_PENALTY_RATE = 0.35       # 睡眠债对能量的惩罚：debt * 0.35 点
MAX_SLEEP_DEBT = 100.0
MAX_LAST_NIGHT_DEBT = 75.0
NIGHT_WINDOW_START_H = 22       # 昨夜证据窗口：前一天 22:00 起
MORNING_CUT_H = 6               # 06:00 之后才把“昨夜”当成已发生的一觉
LATE_NIGHT_PRESSURE_RATE = 0.30  # 23:00 后每多醒 1 分钟累计的睡眠压力（≈18 点/小时）
LATE_NIGHT_PRESSURE_MAX = 50.0

SLEEP_GOOD_CUES = ("睡到自然醒", "早睡", "睡够", "睡饱", "睡得不错", "睡得很好", "补觉")


def _labels(e: int, b: int) -> tuple[str, str, str, str]:
    el = "低" if e < 50 else "高" if e >= 78 else "正常"
    et = "快没电" if e < 25 else "偏低" if e < 50 else "正常" if e < 70 else "有劲"
    bt = "不无聊" if b < 25 else "有点闲" if b < 50 else "走神" if b < 75 else "无聊得慌"
    advice = []
    if el == "低":
        advice.append("精力低：允许歇着/打游戏/追剧/发呆，别逼自己出门/创作/找事")
    elif el == "高":
        advice.append("有劲：可以出门/画画/推进作品，但不用硬排满")
    if b >= 65:
        advice.append("无聊高：可以找点新鲜事（出门/游戏/剧/朋友/旧书店），不用硬学习")
    elif b < 25:
        advice.append("不太无聊：专注手头的事就好")
    return el, et, bt, "；".join(advice)


def _plan_for(session: str, now: datetime.datetime) -> dict:
    from domain.memory import get_state
    try:
        st = get_state(session)
        if str(st.get("day_plan_day") or "") != now.date().isoformat():
            return {}
        p = json.loads(st.get("day_plan") or "{}")
        return p if isinstance(p, dict) else {}
    except Exception:
        return {}


def _activity(plan: dict, now: datetime.datetime) -> str:
    h = now.hour
    key = "morning" if h < 12 else "afternoon" if h < 18 else "evening"
    # 当前时段计划优先：晚上写“画室”就不能被“傍晚去江滩”抢成 outing
    txt = str(plan.get(key) or "")
    if not any(w in txt for w in ("画室", "改静物", "画", "速写", "临摹", "头像单", "作品", "江滩", "江边",
                                   "粮道街", "昙华林", "旧书店", "轮渡", "出门", "逛", "游戏", "开黑",
                                   "追剧", "看剧", "电影", "综艺", "补剧", "睡", "赖床", "躺", "歇着")):
        txt = " ".join(str(plan.get(k) or "") for k in ("outing", "campus", "self_pick", "note"))
    if any(w in txt for w in ("游戏", "开黑")):
        return "game"
    if any(w in txt for w in ("追剧", "看剧", "电影", "综艺", "补剧")):
        return "drama"
    if any(w in txt for w in ("江滩", "江边", "粮道街", "昙华林", "旧书店", "轮渡", "出门", "逛", "出去", "喝奶茶", "外婆", "夷陵", "滨江")):
        return "outing"
    if any(w in txt for w in ("改静物", "画室", "画", "速写", "临摹", "头像单", "作品")):
        return "studio"
    if any(w in txt for w in ("睡", "赖床", "躺", "歇着")):
        return "rest"
    return ""


def _clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(x)))


def _post_lunch_dip(now: datetime.datetime) -> float:
    """午后低谷（餐后困倦 + 节律低谷，约 13:00–15:30）；返回要扣的能量点数。"""
    m = now.hour * 60 + now.minute
    a, b, c, d = 13 * 60, 13 * 60 + 30, 14 * 60 + 30, 15 * 60 + 30
    if a <= m <= b:
        return round(6.0 * (m - a) / (b - a), 1)
    if b < m <= c:
        return 6.0
    if c < m <= d:
        return round(6.0 * (d - m) / (d - c), 1)
    return 0.0


def _rhythm(now: datetime.datetime) -> str:
    """当前生物钟时段说明（节律说明；不参与数值，只给字段/排障用）。"""
    h = now.hour
    if h < 6:
        return "深夜，生物钟在往下掉，该睡了"
    if h < 9:
        return "刚醒，电量慢慢回升"
    if h < 12:
        return "上午清醒，节律高位"
    if h < 13:
        return "午饭后开始犯困"
    if h < 16:
        return "午后低谷（饭后困、注意力散）"
    if h < 18:
        return "傍晚回升"
    if h < 22:
        return "晚上还行"
    return "夜里往下掉，快该睡了"


def _plan_bits(plan: dict) -> list[str]:
    out = []
    for k in ("morning", "afternoon", "evening", "note", "mood", "campus", "self_pick", "outing", "future"):
        v = str(plan.get(k) or "").strip()
        if v:
            out.append(v)
    for e in (plan.get("events") or []):
        if isinstance(e, str) and e.strip():
            out.append(e.strip())
    return out


def _sleep_cue(text: str) -> tuple[float, bool, bool]:
    """从计划/日记文字里读昨夜睡眠线索：返回 (按文字估的缺觉小时, 有熬夜线索, 有睡得好线索)。

    只看“昨夜/昨晚/今天没睡好”这类线索；“今晚要熬夜/晚上熬夜”是还没发生的事，不算昨夜缺觉。
    """
    bad = 0.0
    good = False
    for seg in text.replace("\n", "；").split("；"):
        seg = seg.strip()
        if not seg:
            continue
        future_tonight = ("今晚" in seg or "晚上" in seg) and not any(w in seg for w in ("昨晚", "昨夜", "今天", "今早"))
        if future_tonight and any(w in seg for w in ("熬夜", "通宵", "晚睡")):
            continue
        if "通宵" in seg:
            bad = max(bad, 4.0)
        if "熬夜" in seg:
            bad = max(bad, 1.5)
        if "失眠" in seg:
            bad = max(bad, 1.5)
        if "没睡好" in seg or "没睡够" in seg:
            bad = max(bad, 1.5)
        if "晚睡" in seg:
            bad = max(bad, 1.0)
        if "没睡" in seg and "没睡好" not in seg and "没睡够" not in seg:
            bad = max(bad, 2.0)
        if any(w in seg for w in SLEEP_GOOD_CUES):
            good = True
    return bad, bad > 0, good


def _parse_ts(value) -> datetime.datetime | None:
    try:
        ts = float(value)
        if ts <= 0:
            return None
        return datetime.datetime.fromtimestamp(ts)
    except Exception:
        return None


def _parse_dt_date(value) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(value or "")[:10])
    except Exception:
        return None


def _state_dicts(state: dict) -> tuple[dict, list[dict]]:
    prev: dict = {}
    hist: list[dict] = []
    try:
        raw = state.get("energy_state")
        obj = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(obj, dict):
            prev = obj
    except Exception:
        pass
    try:
        raw = state.get("energy_history")
        obj = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(obj, list):
            hist = [x for x in obj if isinstance(x, dict)]
    except Exception:
        pass
    return prev, hist


def _late_candidates(state: dict, now: datetime.datetime, session: str) -> list[tuple[datetime.datetime, float | None, str]]:
    """昨夜（前一天 22:00 到当天 06:00）还醒着的证据：state 快照、energy_history、最后一条消息时间。"""
    if now.hour < MORNING_CUT_H:
        return []
    start = datetime.datetime.combine(now.date() - datetime.timedelta(days=1), datetime.time(NIGHT_WINDOW_START_H, 0))
    end = datetime.datetime.combine(now.date(), datetime.time(MORNING_CUT_H, 0))
    if now < end:
        end = now
    prev, hist = _state_dicts(state)
    out: list[tuple[datetime.datetime, float | None, str]] = []

    def add(dt, energy, source):
        if dt is not None and start <= dt <= end and dt <= now:
            try:
                en = float(energy) if energy is not None else None
            except Exception:
                en = None
            out.append((dt, en, source))

    for item in hist:
        add(_parse_ts(item.get("at")), item.get("energy"), "history")
    if prev:
        add(_parse_ts(prev.get("at")), prev.get("energy"), "state")
    try:
        from domain.memory import last_message_at
        add(_parse_ts(last_message_at(session)), None, "message")
    except Exception:
        pass
    return out


def _tonight_pressure(now: datetime.datetime) -> float:
    """今晚还醒着（23:00 之后/凌晨）累计的睡眠压力；不是“昨夜欠的债”，是正在欠的。"""
    h, m = now.hour, now.minute
    if h >= 23:
        past = (h - 23) * 60 + m
    elif h < MORNING_CUT_H:
        past = 60 + h * 60 + m
    else:
        return 0.0
    return min(LATE_NIGHT_PRESSURE_MAX, max(0.0, past * LATE_NIGHT_PRESSURE_RATE))


def _log_quality_lost(quality: str) -> float:
    """记录里的主观睡眠质量折算成“缺觉小时”下限（Pilcher et al. 1997：质量与数量都要看）。

    只是工程近似：时长已经够时，明确写“没睡好/失眠/通宵”仍给一个小的缺觉下限；
    “睡得不错/睡得还行”不加；没有质量文字返回 0。
    """
    q = str(quality or "")
    if "通宵" in q:
        return 4.0
    if any(w in q for w in ("没睡好", "失眠", "没睡够")):
        return 1.5
    if any(w in q for w in ("熬夜", "晚睡", "睡得偏晚", "睡得有点晚")):
        return 1.0
    return 0.0


def _usable_sleep_log(state: dict, now: datetime.datetime, session: str) -> dict | None:
    """sleep_log 里“same 昨夜”的真实记录；没有/还没醒/只有 bed/坏数据返回 None（走代理）。"""
    try:
        from domain import sleep as _sleep
        entry = _sleep.last_sleep(session, now, state=state)
    except Exception:
        return None
    if not isinstance(entry, dict) or str(entry.get("day") or "") != now.date().isoformat():
        return None
    if entry.get("wake"):
        try:
            wake_dt = _sleep.entry_wake_dt(entry)
        except Exception:
            wake_dt = None
        if wake_dt is not None and wake_dt > now:
            return None
    elif now.hour < MORNING_CUT_H:
        return None
    if entry.get("hours") is None and not str(entry.get("quality") or "").strip():
        return None
    return entry


def _sleep_model(state: dict, plan: dict, now: datetime.datetime, session: str) -> dict:
    """估算睡眠债/昨夜睡眠/节律；返回供能量公式和输出字段使用的字典。

    事实优先：state.sleep_log 里有“same 昨夜”（day=今天、已醒）的真实 bed/wake/quality 时，
    用真实时长/质量算缺觉；没有才走原来的代理（计划文字/消息时间/电量/旧数据）。
    """
    text = "；".join(_plan_bits(plan))
    for key in ("life_days", "ownlife_days"):
        try:
            d = json.loads(state.get(key) or "{}")
        except Exception:
            d = {}
        if isinstance(d, dict):
            for dd in (now.date() - datetime.timedelta(days=1), now.date()):
                v = str(d.get(dd.isoformat()) or "").strip()
                if v:
                    text += "；" + v
    cue_lost, cue_bad, cue_good = _sleep_cue(text)

    prev, _ = _state_dicts(state)
    prev_date = _parse_dt_date(prev.get("date"))
    delta_days = (now.date() - prev_date).days if prev_date else None
    prev_debt = prev.get("sleep_debt") if prev else None
    prev_energy = prev.get("energy") if prev else None
    prev_energy = float(prev_energy) if prev_energy is not None else None

    wake = datetime.datetime.combine(now.date(), datetime.time(WAKE_MIN // 60, WAKE_MIN % 60))
    hours_awake = max(0.0, (now - wake).total_seconds() / 3600.0) if now >= wake else 0.0

    # --- 1) 昨夜证据：几点还醒着 + 是否低电量 ---
    cands = _late_candidates(state, now, session)
    latest = max(cands, key=lambda x: x[0]) if cands else None
    low_energy = any(en is not None and en < 40 for _, en, _ in cands)
    clock_lost = 0.0
    source = "normal"
    if latest:
        latest_dt, _, source = latest
        eff = latest_dt + datetime.timedelta(minutes=30)   # 收尾/洗漱 30 分钟再睡
        if eff.hour >= 12:
            bed_min = eff.hour * 60 + eff.minute
        else:
            bed_min = 1440 + eff.hour * 60 + eff.minute
        clock_lost = min(5.0, max(0.0, (bed_min - NORMAL_BED_MIN) / 60.0))
    legacy_low = bool(delta_days == 1 and prev_energy is not None and prev_energy < 40 and prev_debt is None)
    if delta_days == 1 and prev_energy is not None and prev_energy < 40:
        low_energy = True
        if not latest:
            source = "legacy"

    # 真实 sleep_log 优先（same 昨夜）；没有/不可用才走下面的代理
    log_entry = _usable_sleep_log(state, now, session)
    log_good = False
    quality_floor = 0.0
    if log_entry:
        source = "log"
        wake_dt = None
        try:
            from domain import sleep as _sleep
            wake_dt = _sleep.entry_wake_dt(log_entry)
        except Exception:
            wake_dt = None
        if wake_dt is not None and wake_dt <= now:
            hours_awake = max(0.0, (now - wake_dt).total_seconds() / 3600.0)
        quality = str(log_entry.get("quality") or "").strip()
        quality_floor = _log_quality_lost(quality)
        raw_hours = log_entry.get("hours")
        hours_lost = 0.0
        if raw_hours is not None:
            try:
                h = float(raw_hours)
                hours_lost = max(0.0, SLEEP_NEED_HOURS - h)
                log_good = h >= SLEEP_NEED_HOURS - 0.5 or any(w in quality for w in SLEEP_GOOD_CUES)
            except Exception:
                hours_lost = 0.0
        lost = min(5.5, max(hours_lost, quality_floor))
        low_energy = low_energy or quality_floor > 0
    else:
        lost = max(clock_lost, cue_lost)
        if legacy_low:
            # 旧数据只有“昨晚低电量”：按电量差补一个缺觉小时数，别让 quality/sleep_hours 说“睡得还行”
            lost = max(lost, min(2.0, max(0.5, (55.0 - float(prev_energy)) / 20.0)))
        if low_energy:
            lost += 0.4
        lost = min(5.5, lost)
    debt_at_wake = min(MAX_LAST_NIGHT_DEBT, lost * DEBT_PER_LOST_HOUR)
    fresh = debt_at_wake * (0.5 ** (hours_awake / DAY_RECOVERY_HALF_LIFE)) if (log_entry or now.hour >= MORNING_CUT_H) else 0.0

    # --- 2) 今晚还在熬的压力 ---
    tonight = _tonight_pressure(now)

    # --- 3) 上一份状态里的残债：当天白天衰减；隔夜只还掉一部分 ---
    carried = 0.0
    if prev:
        if prev_debt is not None:
            try:
                debt0 = float(prev_debt)
            except Exception:
                debt0 = 0.0
            if delta_days == 0:
                prev_at = _parse_ts(prev.get("at"))
                elapsed = max(0.0, (now - prev_at).total_seconds() / 3600.0) if prev_at and prev_at <= now else 0.0
                carried = debt0 * (0.5 ** (elapsed / DAY_RECOVERY_HALF_LIFE))
            elif delta_days == 1:
                carried = debt0 * OVERNIGHT_RECOVERY * (0.5 ** (hours_awake / DAY_RECOVERY_HALF_LIFE))
        elif delta_days == 1 and prev_energy is not None:
            # 旧数据没有 sleep_debt：用昨晚低电量反推一个睡眠债（energy 30 → 40 点上下）
            base = _clamp((55.0 - prev_energy) * 1.6, 0.0, 60.0)
            carried = base * OVERNIGHT_RECOVERY * (0.5 ** (hours_awake / DAY_RECOVERY_HALF_LIFE))

    debt = max(fresh, carried, tonight)
    if log_entry:
        if log_good and quality_floor == 0:
            # 真实睡够/睡得好：残债多还一点（只减残债；不抹掉今夜缺觉/今晚还在熬的压力）
            debt = max(fresh, tonight, max(0.0, carried - 15.0))
    elif cue_good and not cue_bad and not latest:
        # 今天明确写了“睡到自然醒/早睡/睡够”：昨夜这觉补回来一部分（残债不一夜清零）
        debt = max(0.0, debt - 15.0)
    debt = round(_clamp(debt, 0.0, MAX_SLEEP_DEBT), 1)

    # --- 4) 睡眠质量 / 昨夜 slept hours 说明 ---
    late_now = now.hour >= 23 or now.hour < MORNING_CUT_H
    if log_entry:
        raw_hours = log_entry.get("hours")
        try:
            sleep_hours = round(float(raw_hours), 1) if raw_hours is not None else None
        except Exception:
            sleep_hours = None
        quality = str(log_entry.get("quality") or "").strip()
        if quality:
            sleep_quality = quality
        elif lost > 3.5:
            sleep_quality = "像通宵，严重缺觉"
        elif lost >= 2.0:
            sleep_quality = "熬夜了，没睡够"
        elif lost >= 1.0:
            sleep_quality = "睡得偏晚，没睡够"
        elif log_good:
            sleep_quality = "睡得不错"
        else:
            sleep_quality = "睡得还行"
    elif late_now and tonight > 0:
        sleep_hours = 0.0
        sleep_quality = "还在熬夜，没睡" if tonight >= 20 else "睡得晚，还没睡"
        if source == "normal":
            source = "late_night"
    else:
        sleep_hours = round(max(3.0, SLEEP_NEED_HOURS - lost), 1)
        if cue_lost > 3.5 or clock_lost > 3.5 or "通宵" in text:
            sleep_quality = "像通宵，严重缺觉"
        elif "失眠" in text or "没睡好" in text or legacy_low:
            sleep_quality = "没睡好"
        elif cue_lost >= 1.5 or clock_lost > 2.0:
            sleep_quality = "熬夜了，没睡够"
        elif cue_lost > 0.8 or clock_lost > 0.8:
            sleep_quality = "睡得偏晚，没睡够"
        elif cue_lost > 0.1 or clock_lost > 0.1:
            sleep_quality = "睡得有点晚"
        elif cue_good:
            sleep_quality = "睡得不错"
        else:
            sleep_quality = "睡得还行"
    if not log_entry and not latest and source == "normal":
        if cue_bad:
            source = "plan"
        elif cue_good:
            source = "plan"
        elif low_energy:
            source = "state"

    return {"sleep_debt": debt, "sleep_quality": sleep_quality, "sleep_hours": sleep_hours,
            "rhythm": _rhythm(now), "sleep_source": source,
            "sleep_source_kind": "log" if log_entry else "proxy",
            "sleep_bed": log_entry.get("bed") if log_entry else None,
            "sleep_wake": log_entry.get("wake") if log_entry else None,
            "sleep_log_day": log_entry.get("day") if log_entry else None,
            "sleep_penalty": int(round(debt * SLEEP_PENALTY_RATE)),
            "low_energy_evidence": low_energy}


def _compute(session: str, now: datetime.datetime, plan: dict | None = None) -> dict:
    plan = _plan_for(session, now) if plan is None else plan
    try:
        from domain.memory import get_state
        state = get_state(session) or {}
    except Exception:
        state = {}

    circadian = HOUR_ENERGY.get(now.hour, 55)
    e = float(circadian)
    b = float(HOUR_BOREDOM.get(now.hour, 35))
    components: dict[str, float] = {"circadian": float(circadian)}

    # 餐后低谷 + 睡眠债：双过程模型的工程近似
    dip = _post_lunch_dip(now)
    e -= dip
    components["post_lunch_dip"] = -dip if dip else 0.0
    sleep = _sleep_model(state, plan, now, session)
    sleep_pen = float(sleep["sleep_debt"]) * SLEEP_PENALTY_RATE
    e -= sleep_pen
    components["sleep_debt"] = -sleep_pen if sleep_pen else 0.0

    act = _activity(plan, now)
    in_class = False
    try:
        from domain import world
        in_class = bool(world._period(world.classes(now), now))
    except Exception:
        pass
    exam_delta = 0.0
    try:
        from domain import world
        phase = world.vacation(now.date()).get("phase")
        if phase == "exam":
            exam_delta = -8.0
            b += 6.0
        elif phase == "pre":
            exam_delta = -5.0
            b += 5.0
    except Exception:
        pass
    e += exam_delta
    components["exam"] = exam_delta

    class_delta = -8.0 if in_class else 0.0
    if in_class:
        b += 10.0
    e += class_delta
    components["in_class"] = class_delta

    plan_delta = 0.0
    if str(plan.get("energy") or "") == "低":
        plan_delta = -12.0
    elif str(plan.get("energy") or "") == "高":
        plan_delta = 6.0
    e += plan_delta
    components["plan"] = plan_delta

    act_delta = 0.0
    if act == "studio":
        act_delta = -8.0
        b -= 5.0
    elif act == "outing":
        act_delta = -3.0
        b -= 18.0
    elif act == "game":
        act_delta = 2.0
        b -= 15.0
    elif act == "drama":
        act_delta = 3.0
        b -= 12.0
    elif act == "rest":
        act_delta = 8.0
        b -= 3.0
    e += act_delta
    components["activity"] = act_delta

    pick_delta = 0.0
    if any(w in str(plan.get("self_pick") or "") for w in ("歇着", "随便")):
        pick_delta = 5.0
        e += pick_delta
        b -= 2.0
    components["self_pick"] = pick_delta

    e = max(0, min(100, int(round(e))))
    b = max(0, min(100, int(round(b))))
    el, et, bt, adv = _labels(e, b)
    debt = float(sleep["sleep_debt"])
    if debt >= 40:
        adv = (adv + "；" if adv else "") + "昨晚缺觉，今天电量掉得快：先保底、别硬撑，能歇就歇"
    elif debt >= 20:
        adv = (adv + "；" if adv else "") + "昨晚没睡够，今天电量起得慢，别硬排满"
    return {"energy": e, "boredom": b, "energy_level": el, "energy_label": et, "boredom_label": bt,
            "advice": adv, "activity": act, "in_class": in_class, "at": now.timestamp(),
            "date": now.date().isoformat(),
            "sleep_debt": debt, "sleep_quality": sleep["sleep_quality"], "sleep_hours": sleep["sleep_hours"],
            "rhythm": sleep["rhythm"], "sleep_source": sleep["sleep_source"],
            "sleep_source_kind": sleep["sleep_source_kind"],
            "sleep_bed": sleep["sleep_bed"], "sleep_wake": sleep["sleep_wake"],
            "sleep_log_day": sleep["sleep_log_day"],
            "sleep_penalty": sleep["sleep_penalty"], "post_lunch_dip": round(dip, 1),
            "circadian": circadian, "components": components,
            "low_energy_evidence": sleep["low_energy_evidence"]}


def predict(session: str, now: datetime.datetime | None = None, plan: dict | None = None) -> dict:
    return _compute(session, now or datetime.datetime.now(), plan)


def current(session: str, now: datetime.datetime | None = None) -> dict:
    """算当前状态并写 state.energy_state（另写 energy_history 供睡眠债推断）；用于真实时间变化。"""
    from domain.memory import get_state, set_state
    dt = now or datetime.datetime.now()
    out = predict(session, dt)
    try:
        set_state("energy_state", json.dumps(out, ensure_ascii=False), session_id=session)
        try:
            st = get_state(session) or {}
            hist = json.loads(st.get("energy_history") or "[]")
        except Exception:
            hist = []
        if not isinstance(hist, list):
            hist = []
        hist = [h for h in hist if isinstance(h, dict)]
        hist.append({"date": out["date"], "at": out["at"], "energy": out["energy"],
                     "sleep_debt": out.get("sleep_debt", 0.0)})
        set_state("energy_history", json.dumps(hist[-48:], ensure_ascii=False), session_id=session)
    except Exception:
        pass
    return out


def day_level(session: str, day: datetime.date) -> str:
    """当天整体精力：昨晚熬到低电量/睡眠债高，今天算低；否则看上午 10 点预测（含睡眠债）。"""
    try:
        from domain.memory import get_state
        st = get_state(session)
        es = json.loads(st.get("energy_state") or "{}")
        if isinstance(es, dict) and es.get("date") == (day - datetime.timedelta(days=1)).isoformat():
            energy = float(es.get("energy") or 100)
            debt = es.get("sleep_debt")
            if debt is None:
                debt = max(0.0, (55.0 - energy) * 1.6)   # 旧数据：低电量反推睡眠债
            try:
                debt = float(debt)
            except Exception:
                debt = 0.0
            if energy < 40 or debt >= 45:
                return "低"
            if energy >= 80 and debt < 25:
                return "高"
    except Exception:
        pass
    dt = datetime.datetime.combine(day, datetime.time(10, 0))
    return predict(session, dt).get("energy_level", "正常")
