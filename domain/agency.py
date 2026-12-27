"""她的主观能动性：先看自己现在有什么、缺什么、累不累、心情底色，再自己决定今天做什么。

不是替她排满，也不是让 LLM 随机抽：程序先把她的状态摊开（日程/课表、电量、心情底色、
画材物品库、手头作品、校园任务、想做清单、钱、关系降温、几天没出门、上次打听以后的事），
给每个“今天可以做”的选项打分、写理由；她自己选一个主决定 + 一件自己找的小事 + 今天不做什么。
dayplan 只负责把这个决定写成一天的三段；聊天里她可以按这个决定解释“为什么今天去江滩/不接单”。

研究依据（论文题名/卷期已核；见 docs/experiments/papers-simulation-2026-12-16.md、docs/experiments/papers-motivation-2026-12-15.md）：
- 自我决定理论 SDT（Deci & Ryan, 2000, *The "what" and "why" of goal pursuits*,
  Psychological Inquiry 11(4)）：autonomy/competence/relatedness 三种基本需要满足度进 snapshot
  和候选打分（需要越没被满足，越会被能补它的选项吸引）；self_pick 不是 KPI（不积分/不连续天数）；
  冷却/被管太多 → autonomy 受挫（是环境控制，不是她“不乖”）。
- 自我一致（Sheldon & Elliot, 1999, *Goal striving, need satisfaction, and longitudinal well-being:
  The self-concordance model*, JPSP 76(3)）：self_pick 优先“自己想/价值认同”的 want，不优先“应该做”的。
- 执行意图（Gollwitzer, 1999, *Implementation intentions: Strong effects of simple plans*,
  American Psychologist 54(7)）：主决定和 self_pick 都带 if_then（如果……就先……），小到能启动。
- 可能自我（Markus & Nurius, 1986, *Possible selves*, American Psychologist 41(9)）：
  future 的 possible_selves 进入候选/理由；只引用“可能先看看哪个”，不替她定死（choice 默认“还没定”）。
- 自我效能（Bandura, 1977, *Self-efficacy: Toward a unifying theory of behavioral change*,
  Psychological Review 84(2)）：由最近作品推进/完成/搁置 + agency_log 成败记录给 self_efficacy；
  低效能把大任务拆成“先做十分钟”的小步，高效能才推大任务；失败不追责，休息不算失败。
- 新起点效应（Dai, Milkman & Riis, 2014, *The fresh start effect: Temporal landmarks motivate
  aspirational behavior*, Management Science 60(10)）：周一/月初/开学等时间地标给“重新开始”轻度加成，
  只加在能重新开头的小步上，不立大 flag。
- 计划谬误（Kahneman & Tversky, 1979, *Intuitive prediction: Biases and corrective procedures*）：
  not_today 里留 buffer/限额，不把一天排满（给她留一段缓冲）。
- 行为激活（Lewinsohn, 1974, *A behavioral approach to depression*；Cuijpers, van Straten & Warmerdam,
  2007, *Behavioral activation treatments of depression: A meta-analysis*, Clinical Psychology Review 27(3)）：
  情绪低时给“小而愉快/能启动的事”（泡杯热的/下楼十分钟/画两笔），不是只让她休息或硬扛；
  低电量/崩时休息仍优先，self_pick 仍可“今天想歇着”。

存 state.agency_state（当天）和 state.agency_log（最近 14 天）；不动关系、不花钱。
"""
from __future__ import annotations
import datetime, json

from domain import world as _world

WEEKDAY = "一二三四五六日"
AGENCY_WORDS = ("决定", "怎么想", "为什么", "打算", "安排", "计划", "想干嘛", "想做什么", "今天", "在干嘛", "忙什么", "做什么")
NEEDS = ("autonomy", "competence", "relatedness")
PRODUCTIVE_IDS = ("studio", "study", "outing", "social", "family", "buy", "future", "activate")

# 成败记录用的词（“休息/歇着/摆烂”不算失败，不扣自我效能）
SUCCESS_WORDS = ("做到", "完成", "推进", "去了", "画了", "写了", "问了", "搞定", "上交", "开始", "试了",
                 "撑住", "做成", "改完", "画完", "交了", "评图", "练了", "做到了")
SETBACK_WORDS = ("卡住", "没做成", "没去", "没画", "搁置", "放弃", "搞砸", "拖延", "没动", "失败", "又没",
                 "没写", "没交", "没做完", "没起来")
# 旧日志只有 why/rationale、没有 outcome 时更保守：只认明确的“没做成”类说法，
# 不把“静物还没交”（只是任务状态）误判成失败。
BLOB_SETBACK = ("卡住", "没做成", "没去", "没画", "搁置", "放弃", "搞砸", "拖延", "没动", "失败", "又没")
REST_WORDS = ("休息", "歇", "摆烂", "缓", "躺")
LIFE_SUCCESS = ("画完", "改完", "交上", "交了", "做完", "推进", "问了", "评图", "过了", "画顺", "松了", "去成了")
LIFE_SETBACK = ("没画", "没做成", "没去", "卡住", "又没", "搞砸", "放弃", "搁置", "拖延", "被老师", "擦掉", "挑刺")
CONTROL_WORDS = ("管我", "管太多", "我管", "应该", "必须", "催我", "又催", "为你好", "听话", "安排我", "控制", "逼我")
LONELY_WORDS = ("没人", "一个人", "孤立", "都走了", "没人理")


def _load_data() -> dict:
    try:
        return _world._load() or {}
    except Exception:
        return {}


def _low(text: str) -> bool:
    return any(k in (text or "") for k in ("最后", "见底", "快没", "快用完", "得买", "下周", "紧"))


def _clamp(v: float, lo: float = 0, hi: float = 100) -> float:
    return max(lo, min(hi, float(v)))


def _log_of(st: dict) -> list[dict]:
    try:
        log = json.loads((st or {}).get("agency_log") or "[]")
        return [x for x in log if isinstance(x, dict)] if isinstance(log, list) else []
    except Exception:
        return []


def _works_of(st: dict) -> list[dict]:
    try:
        works = json.loads((st or {}).get("her_works") or "[]")
        return [w for w in works if isinstance(w, dict)] if isinstance(works, list) else []
    except Exception:
        return []


def _life_of(st: dict) -> dict:
    try:
        life = json.loads((st or {}).get("life_days") or "{}")
        return life if isinstance(life, dict) else {}
    except Exception:
        return {}


def _task_due(day: datetime.date, tasks: list) -> list[dict]:
    out = []
    for t in tasks or []:
        if not isinstance(t, dict):
            continue
        due = str(t.get("due") or "")[:10]
        try:
            d = datetime.date.fromisoformat(due)
        except ValueError:
            continue
        out.append({"what": t.get("what", ""), "due": due, "days": (d - day).days, "status": t.get("status", "")})
    return sorted(out, key=lambda x: x["days"])


def _days_since_outing(day: datetime.date, st: dict) -> int | None:
    last = str(st.get("last_outing_day") or "")[:10]
    try:
        return max(0, (day - datetime.date.fromisoformat(last)).days)
    except ValueError:
        pass
    try:
        life = json.loads(st.get("life_days") or "{}")
        for k in sorted(life, reverse=True):
            if k < day.isoformat() and any(w in str(life[k]) for w in ("江滩", "江边", "出门", "逛", "粮道街", "昙华林", "旧书店", "轮渡", "橘子")):
                return max(0, (day - datetime.date.fromisoformat(k)).days)
    except Exception:
        pass
    return None


def _outcome_kind(text: str) -> str:
    """把“做成/卡住/休息”归一类；先判 setback，免得“没做成”被“做成”误判成功。"""
    t = str(text or "")
    if not t:
        return ""
    if any(k in t for k in SETBACK_WORDS):
        return "setback"
    if any(k in t for k in SUCCESS_WORDS):
        return "success"
    if any(k in t for k in REST_WORDS):
        return "rest"
    return ""


def _self_efficacy(all_works: list, log: list, life: dict) -> tuple[int, str]:
    """自我效能（Bandura 1977）：最近作品推进/完成/搁置 + agency_log 成败 + 最近日记。

    休息/歇着不算失败；旧日志没有 outcome 时，做过一件需要出门/开始的事算小成功，不扣分。
    """
    score = 50.0
    bits: list[str] = []
    active_n = done_n = shelved_n = 0
    for w in all_works or []:
        if not isinstance(w, dict):
            continue
        stage = str(w.get("stage") or "")
        if stage in ("完成", "交作业", "评图"):
            done_n += 1
        elif stage == "搁置":
            shelved_n += 1
        else:
            active_n += 1
    score += min(14, active_n * 4) + min(14, done_n * 6) - min(12, shelved_n * 6)
    if done_n:
        bits.append(f"{done_n} 件作品完成/评图")
    if active_n:
        bits.append(f"{active_n} 件在推进")
    if shelved_n:
        bits.append(f"{shelved_n} 件搁置")
    success = setback = 0
    for entry in (log or [])[-7:]:
        if not isinstance(entry, dict):
            continue
        oc = str(entry.get("outcome") or "").strip()
        kind = _outcome_kind(oc) if oc else ""
        if kind == "success":
            success += 1
        elif kind == "setback":
            setback += 1
        elif kind == "rest":
            continue
        elif not oc:
            blob = str(entry.get("why") or "") + " " + str(entry.get("rationale") or "")
            if any(w in blob for w in BLOB_SETBACK):
                setback += 1
            elif str(entry.get("id") or "") in PRODUCTIVE_IDS:
                success += 1
    score += min(16, success * 4) - min(15, setback * 5)
    if success:
        bits.append(f"最近 {success} 次有推进/尝试")
    if setback:
        bits.append(f"最近 {setback} 次卡住/没做成")
    life_success = life_setback = 0
    if isinstance(life, dict):
        for k in sorted(life)[-3:]:
            txt = str(life[k] or "")
            if any(w in txt for w in LIFE_SUCCESS):
                life_success += 1
            if any(w in txt for w in LIFE_SETBACK):
                life_setback += 1
    score += min(6, life_success * 2) - min(9, life_setback * 3)
    if life_setback:
        bits.append("最近被否定/卡住过")
    if life_success:
        bits.append("最近有做成的小事")
    val = int(round(_clamp(score, 20, 95)))
    note = "；".join(bits[:3]) if bits else "最近没什么成败记录，先按平常算"
    return val, note


def _needs(log: list, life: dict, cool: dict, wants: list, outing_days: int | None,
           self_efficacy: int) -> tuple[dict, list[str]]:
    """SDT 三种基本需要满足度（0-100，越高越满足）：自主/胜任/归属。"""
    notes: list[str] = []
    recent_life = " ".join(str(life[k] or "") for k in sorted(life)[-2:]) if isinstance(life, dict) else ""
    # 自主：被控制/被催/冷却 → 受挫；允许自己选、自己歇 → 不被扣
    autonomy = 62.0
    if cool:
        c = int(float(cool.get("count") or 1))
        autonomy -= 18 + min(8, max(0, c - 1) * 4)
        notes.append("刚被嫌管太多/在冷却，自主受挫")
    if any(k in recent_life for k in CONTROL_WORDS):
        autonomy -= 8
        notes.append("最近被催/被安排，自主受挫")
    autonomy = _clamp(autonomy, 10, 95)
    # 胜任：跟最近推进/成败走（自我效能）
    competence = _clamp(50.0 + (float(self_efficacy) - 50.0) * 0.9, 10, 95)
    # 归属：想清单/最近出门/社交记录/冷却/孤独
    relatedness = 50.0
    wtxt = " ".join(str(w.get("text") or "") for w in wants or [])
    if any(k in wtxt for k in ("火锅", "室友", "阿禾", "奶茶", "拼", "朋友", "同学", "约")):
        relatedness += 6
    if any(k in wtxt for k in ("年糕", "猫", "家里", "外婆", "家人", "妈", "爸")):
        relatedness += 6
    if outing_days is not None and outing_days >= 2:
        relatedness -= 6
        notes.append(f"{outing_days} 天没出门，有点缺人味")
    for entry in (log or [])[-5:]:
        if isinstance(entry, dict) and str(entry.get("id") or "") in ("social", "family", "outing"):
            relatedness += 4
    if cool:
        relatedness -= 6
    if any(k in recent_life for k in LONELY_WORDS):
        relatedness -= 8
        notes.append("最近有点一个人")
    relatedness = _clamp(relatedness, 10, 95)
    return {"autonomy": int(round(autonomy)), "competence": int(round(competence)),
            "relatedness": int(round(relatedness))}, notes[:4]


def _need_delta(needs: dict, need_tag: str) -> float:
    """候选能补哪种需要：越缺（低于 55）越有吸引力，满足了就少一点“补课”动力；±3 内，轻度。"""
    parts = [p for p in str(need_tag or "").split("+") if p in (needs or {})]
    if not parts:
        return 0.0
    level = sum(float(needs[p]) for p in parts) / len(parts)
    return round(max(-3.0, min(3.0, (55.0 - level) * 0.15)), 1)


def _fresh_start(day: datetime.date, data: dict | None = None) -> dict:
    """新起点效应（Dai et al. 2014）：周一/月初/开学是“重新开始”的时间地标，轻度加成。"""
    markers: list[str] = []
    if day.weekday() == 0:
        markers.append("周一")
    if day.day == 1:
        markers.append("月初")
        if day.month == 1:
            markers.append("元旦")
    cal = (data or {}).get("campus_calendar") or {}
    starts = {str(cal.get("next_semester") or ""), f"{day.year}-09-01"}
    if day.isoformat() in starts or (day.month, day.day) == (9, 1):
        markers.append("开学")
    note = ("；".join(markers) + "，可以当个重新开始的小由头（轻轻开个头，不立大 flag）") if markers else ""
    return {"active": bool(markers), "markers": markers, "marker": "、".join(markers), "note": note}


def snapshot(session: str, day: datetime.date, now: datetime.datetime | None = None) -> dict:
    now = now or datetime.datetime.combine(day, datetime.time(7, 0))
    data = _load_data()
    try:
        from domain import energy as _energy
        level = _energy.day_level(session, day)
    except Exception:
        level = "正常"
    e_num = 45 if level == "低" else 72 if level == "正常" else 88
    try:
        from domain import emotion as _em
        base = _em.baseline(session, now)
    except Exception:
        base = {"label": "底色平稳", "valence": 0.0}
    try:
        from domain import cooling as _cool
        cool = _cool.active(session, now.timestamp())
    except Exception:
        cool = {}
    try:
        from domain.memory import get_state
        st = get_state(session)
    except Exception:
        st = {}
    log = _log_of(st)
    recent_ids = [str(x.get("id") or "") for x in log[-3:]]
    recent_pick = str((log[-1] or {}).get("self_pick") or "") if log else ""
    inv = data.get("inventory") or {}
    flags = {
        "canvas_low": _low(str(inv.get("画布") or "")),
        "paint_low": _low(str(inv.get("颜料") or "")) or _low(str(inv.get("松节油") or "")),
        "money_tight": _low(str(inv.get("钱") or "")),
    }
    try:
        from domain import wants as _wants
        wants = _wants.ensure_wants(session, day.isoformat()) if session else []
        wants = [w for w in wants if isinstance(w, dict) and w.get("status") != "完成"]
    except Exception:
        wants = []
    all_works = _works_of(st)
    works = [w for w in all_works if w.get("stage") not in ("完成", "交作业", "评图", "搁置")]
    life = _life_of(st)
    outing_days = _days_since_outing(day, st)
    self_efficacy, efficacy_note = _self_efficacy(all_works, log, life)
    need_vals, need_notes = _needs(log, life, cool, wants, outing_days, self_efficacy)
    fresh = _fresh_start(day, data)
    fut: dict = {}
    if session:
        try:
            from domain import future as _future
            fut = _future.ensure_future(session, day.isoformat())
        except Exception:
            fut = {}
    if not isinstance(fut, dict) or not fut:
        try:
            fut = json.loads(st.get("her_future") or "{}")
        except Exception:
            fut = {}
    if not isinstance(fut, dict):
        fut = {}
    explored = [x for x in (fut.get("explored") or []) if isinstance(x, dict)]
    last_explore_days = None
    if explored:
        try:
            last = max(datetime.date.fromisoformat(str(x.get("day") or "")[:10]) for x in explored if x.get("day"))
            last_explore_days = max(0, (day - last).days)
        except Exception:
            pass
    ps_rows = [s for s in (fut.get("possible_selves") or []) if isinstance(s, dict)]
    suggested = None
    try:
        from domain import future as _future
        suggested = _future.suggest(fut)
    except Exception:
        suggested = None
    ps_snap = [{"id": s.get("id"), "name": s.get("name"), "status": s.get("status"),
                "explore_count": int(s.get("explore_count") or 0), "leaning": bool(s.get("leaning"))}
               for s in ps_rows]
    tasks = _task_due(day, data.get("campus_tasks") or [])
    table = []
    try:
        table = _world.classes(day=day)
    except Exception:
        pass
    try:
        vac = _world.vacation(day)
    except Exception:
        vac = {}
    return {
        "date": day.isoformat(), "weekday": WEEKDAY[day.weekday()], "on_break": vac.get("phase") == "break",
        "classes": [f"{t[1]} {t[0]}" for t in table], "energy": level, "energy_num": e_num,
        "mood": base, "cooling": cool, "inventory": inv, "flags": flags,
        "tasks": tasks, "works": works, "wants": wants,
        "outing_days": outing_days,
        "future": {"choice": fut.get("choice", "还没定"), "last_explore_days": last_explore_days,
                   "next": fut.get("next") or [], "possible_selves": ps_snap,
                   "suggested": ({"id": suggested.get("id"), "name": suggested.get("name")} if suggested else {})},
        "money_tight": flags["money_tight"], "recent_ids": recent_ids, "recent_pick": recent_pick,
        "needs": need_vals, "need_notes": need_notes,
        "self_efficacy": self_efficacy, "efficacy_note": efficacy_note,
        "fresh_start": fresh,
    }


def _pick_want(wants: list, avoid: str = "", low: bool = False) -> dict | None:
    if low:
        return None
    pool = [w for w in wants if not any(k in str(w.get("text") or "") for k in ("火锅", "江汉路", "逛街"))]
    if not pool:
        pool = wants
    # 自我一致（Sheldon & Elliot 1999）：先挑自己想/价值认同的，不先挑“应该做”的
    try:
        from domain import wants as _wants_mod
        high = [w for w in pool if _wants_mod.concordance_of(w) >= 60]
        if high:
            pool = high
    except Exception:
        pass
    for w in pool:
        if str(w.get("text") or "") not in (avoid or ""):
            return w
    return pool[0] if pool else None


def _cand_if_then(cid: str, snap: dict, place: str = "") -> str:
    """主决定的执行意图：如果……就先……（小到能启动；Gollwitzer 1999）。"""
    ps = ((snap.get("future") or {}).get("suggested") or {}).get("name") or ""
    return {
        "rest": "如果今晚回到宿舍/下课，就先躺下刷两集剧或打一把游戏，不硬撑着找事做",
        "leisure": "如果晚上没事，就先看两集剧/听歌发呆，不要求有意义",
        "studio": "如果晚上到画室，就先调色/改静物的一小块，不要求一次画完",
        "outing": f"如果下课/傍晚天还亮，就先出门去{place or '江边'}，不用等有人陪",
        "study": "如果下午/晚上坐下，就先列 PPT 分工三行/填综测一栏，再决定要不要继续",
        "social": "如果晚上/周末大家有空，就先发一句问阿禾/室友要不要拼奶茶或火锅",
        "future": (f"如果白天/晚上有半小时，就先为「{ps}」问一句/查一下" if ps
                   else "如果白天/晚上有半小时，就先问学长一句或查一个院校/招聘要求"),
        "buy": "如果课后顺路，就先进画材店问价/只买必需的那一样",
        "family": "如果晚上吃完饭，就先给家里打个电话/给年糕挑一样东西",
        "activate": "如果觉得心里堵/不想动，就先做一件五分钟的小事：泡杯热的、下楼走十分钟，或把速写本翻开画两笔",
    }.get(cid, "")


def candidates(snap: dict, day: datetime.date) -> list[dict]:
    e = snap["energy_num"]; mood = float((snap.get("mood") or {}).get("valence") or 0)
    base = str((snap.get("mood") or {}).get("label") or "底色平稳")
    low_energy = e < 50
    can_break = low_energy and mood <= -0.25
    mood_low = mood <= -0.25
    money = snap["money_tight"]; inv = snap["flags"]
    days_out = snap["outing_days"]
    need_out = days_out is not None and days_out >= 2
    tasks = {t["what"]: t["days"] for t in snap["tasks"]}
    ppt_soon = any(d <= 7 for w, d in tasks.items() if "PPT" in w or "小组" in w)
    zongce_soon = any(d <= 10 for w, d in tasks.items() if "综测" in w)
    exam_soon = any(d <= 14 for w, d in tasks.items() if "期末" in w or "美术史" in w)
    has_work = bool(snap["works"])
    wants_txt = " ".join(str(w.get("text") or "") for w in snap["wants"])
    want_social = any(k in wants_txt for k in ("火锅", "室友", "阿禾", "奶茶", "拼"))
    want_family = any(k in wants_txt for k in ("年糕", "猫", "家里", "外婆"))
    fut = snap.get("future") or {}
    last_exp = fut.get("last_explore_days")
    future_due = last_exp is None or last_exp >= 3
    outings = (_load_data().get("home_outings" if snap["on_break"] else "outings") or ["去江滩走走"])
    outing_place = outings[day.toordinal() % len(outings)]
    needs = snap.get("needs") or {}
    eff = int(snap.get("self_efficacy") or 50)
    low_eff = eff < 45
    high_eff = eff >= 65
    fresh = bool((snap.get("fresh_start") or {}).get("active"))
    ps = fut.get("suggested") or {}
    ps_id = str(ps.get("id") or "")
    ps_name = str(ps.get("name") or "")
    ps_names = [str(s.get("name") or "") for s in (fut.get("possible_selves") or [])
                if isinstance(s, dict) and s.get("id") != "not_sure" and s.get("name")]
    ps_all = "、".join(ps_names[:3]) or "考研/工作室接单/回家考编"
    cands: list[dict] = []

    def add(cid, label, kind, raw, why, when="", feeling="", place="", with_who="",
            need="autonomy", size="中", restart=False, eff_delta=0.0, extra=None):
        nd = _need_delta(needs, need)
        ed = round(float(eff_delta), 1)
        fb = 3.0 if (fresh and restart) else 0.0
        c = {"id": cid, "label": label, "kind": kind, "score": round(raw + nd + ed + fb, 1), "why": why,
             "when": when, "feeling": feeling, "place": place, "with": with_who,
             "need": need, "size": size, "if_then": _cand_if_then(cid, snap, place),
             "need_delta": nd, "eff_delta": ed, "fresh_bonus": fb}
        if extra:
            c.update(extra)
        cands.append(c)

    # 休息/摆烂：电量低、底色低、崩的时候最该被允许（休息不算失败，不扣自我效能）
    s = 28 + (24 if e < 40 else 12 if low_energy else 0) + (22 if can_break else 0) + (10 if mood < -0.1 else 0)
    add("rest", "下课回宿舍歇着，打游戏/追剧/补觉", "休息", s,
        f"{'电量低' if low_energy else '电量一般'}、{base}" + ("；今天允许摆烂" if can_break else "")
        + ("；底色低，行为激活也留了小事，想动再动" if mood_low else ""),
        when="晚上", feeling="松一点，不用再撑", need="autonomy", size="小步")

    # 画室：手头有活、画布只剩最后一张、钱紧，就收尾、不开新坑；低效能时拆成十分钟小步
    s = 38 + (14 if has_work else 0) + (8 if e >= 55 else -8 if e < 45 else 0) + (-28 if can_break else 0) + (-8 if mood < -0.2 else 0)
    if inv["canvas_low"]:
        s -= 4
    if ppt_soon and not can_break:
        s -= 3
    if low_eff:
        studio_label = ("先拿最后一张画布画十分钟小稿，不急着收尾" if inv["canvas_low"]
                        else "在画室先改一小块静物/头像，画十分钟也算")
        studio_why = (("静物还没交" if has_work else "手头没在做的作品")
                      + "；自我效能低，先来一小步，不要求画完" + ("；画布只剩最后一张" if inv["canvas_low"] else ""))
    elif high_eff:
        studio_label = ("用最后一张画布把静物收尾，不开新画" if inv["canvas_low"]
                        else "把静物往前推一步：改完这一版/收个尾")
        studio_why = (("静物还没交" if has_work else "手头没在做的作品")
                      + "；最近推进顺，可以推大一点" + ("；画布只剩最后一张" if inv["canvas_low"] else ""))
    else:
        studio_label = "用最后一张画布把静物收尾，不开新画" if inv["canvas_low"] else "在画室改静物/头像"
        studio_why = ("静物还没交" if has_work else "手头没在做的作品") + ("；画布只剩最后一张" if inv["canvas_low"] else "") \
            + ("；今天电量不够硬磨" if can_break else "")
    add("studio", studio_label, "创作", s, studio_why,
        when="晚上", feeling="往前挪一点/也可能越画越烦", place="画室", need="competence",
        size="小步" if low_eff else "大" if high_eff else "中", restart=True,
        eff_delta=3.0 if low_eff else 4.0 if high_eff else 0.0)

    # 出门：两天没出、电量还够、底色低想透口气；钱紧/崩就不勉强
    s = 20 + (35 if need_out else 0) + (10 if e >= 50 else -8 if low_energy else 0) + (12 if mood < -0.1 and e >= 45 else 0) + (8 if snap["mood"].get("label") == "底色偏松" else 0) - (8 if money else 0) - (34 if can_break else 0)
    add("outing", f"{outing_place}", "出门", s,
        (f"{days_out} 天没出门" if need_out else "最近出过门") + ("；钱紧，挑不花钱的" if money else "")
        + ("；今天电量不够" if can_break else ""), when="傍晚/课后", feeling="松一点/看到点别的",
        place=outing_place, need="autonomy+relatedness", size="中")

    # 小组/作业：PPT、综测、期末压着就优先，但不逼崩的人；低效能时只要求先做十分钟
    s = 20 + (18 if ppt_soon else 0) + (8 if zongce_soon else 0) + (10 if exam_soon else 0) + (8 if e >= 45 else 0) - (20 if can_break else 0)
    study_deadlines = ("小组 PPT 快交了" if ppt_soon else "") + ("；综测要填" if zongce_soon else "") + ("；期末压着" if exam_soon else "")
    if low_eff:
        study_label = ("先把小组 PPT 分工写三行/填综测一栏（十分钟就停）" if (ppt_soon or zongce_soon)
                       else "先复习十分钟/写三行笔记，不硬啃")
        study_why = study_deadlines + "；自我效能低，先拆小一步"
    elif high_eff:
        study_label = "把小组 PPT 分工定下来/综测填完，往前赶一截"
        study_why = study_deadlines + "；最近有进展，能多推一点"
    else:
        study_label = "把小组 PPT 分工往前赶/填综测/复习"
        study_why = study_deadlines
    add("study", study_label, "学业", s, study_why, when="下午/晚上", feeling="烦但少一件事",
        need="competence", size="小步" if low_eff else "大" if high_eff else "中", restart=True,
        eff_delta=3.0 if low_eff else 4.0 if high_eff else 0.0)

    # 社交：想火锅/阿禾/室友，且钱和电量允许
    s = 16 + (18 if want_social else 0) + (10 if e >= 50 else 0) + (8 if mood >= 0 else 0) - (16 if money else 0) - (24 if can_break else 0)
    add("social", "约阿禾/室友拼奶茶或火锅，缓一下", "关系", s,
        ("清单里有火锅/室友" if want_social else "最近没怎么见朋友") + ("；钱紧，只能小份" if money else ""),
        when="晚上/周末", feeling="有人味儿", with_who="阿禾/小唐", need="relatedness", size="中")

    # 为以后打听：每周一次，不天天焦虑；引用可能自我，但不替她定死
    s = 14 + (22 if future_due else 4) + (8 if e >= 55 and mood >= 0 else 0) - (14 if can_break else 0)
    ps_step = {"kaoyan": "问学长/查目标院校", "baoyan": "问保研条件/绩点要求", "studio": "整理作品集/问接单的门路",
               "kaobian": "查考编/教资的要求", "shixi": "看招聘要求/问实习"}.get(ps_id, "问学长/查院校/整理作品集")
    if low_eff:
        future_label = f"先为「{ps_name}」问一句/查一下（十分钟）" if ps_name else "先问学长一句/查一个院校（十分钟）"
    elif high_eff:
        future_label = f"为「{ps_name}」多打听一步：{ps_step}" if ps_name else "问学长/查院校/整理作品集，花二十分钟"
    else:
        future_label = f"为「{ps_name}」花二十分钟：{ps_step}" if ps_name else "问学长/查院校/整理作品集，花二十分钟"
    future_why = (("好几天没打听以后了" if future_due else "最近刚打听过")
                  + (f"；可能先看看「{ps_name}」（{ps_all}都还只是可能，还没定）" if ps_name else "")
                  + ("；今天电量低，先不逼" if can_break else ""))
    add("future", future_label, "以后", s, future_why, when="白天/晚上",
        feeling="可能更迷茫，也可能踏实一点", need="autonomy", size="小步" if low_eff else "中", restart=True,
        eff_delta=3.0 if low_eff else 2.0 if high_eff else 0.0,
        extra={"possible_self": ps_id, "possible_self_name": ps_name})

    # 补货：画布/颜料见底，钱紧就只买必需
    s = 6 + (18 if inv["canvas_low"] else 0) + (12 if inv["paint_low"] else 0) + (6 if e >= 50 else 0)
    add("buy", ("去买最后一张画布/补钛白，只买必需" if not money else "先算算画布钱，能缓就缓"), "物品", s,
        ("画布/颜料见底" if (inv["canvas_low"] or inv["paint_low"]) else "东西还够") + ("；钱紧" if money else ""),
        when="课后顺路", feeling="踏实一点/肉疼", place="画材店/超市", need="autonomy+competence", size="中")

    # 行为激活（低情绪时）：小而愉快/能启动的事，不是只休息；电量低也挑不费劲的
    s = (12 + (30 if mood_low else 0) + (8 if mood <= -0.4 else 0) + (8 if low_energy else 0)
         + (12 if can_break else 0) + (6 if not has_work else 0) + (4 if e >= 40 else 0))
    add("activate", "做一件小而愉快/能启动的事：泡杯热的、下楼走十分钟，或把速写本翻开画两笔", "小事", s,
        ("底色低/心里堵" if mood_low else "先动一下")
        + "；行为激活：挑一件小而愉快/能启动的，先做五分钟，不要求心情马上好"
        + ("；电量低，挑不费劲的" if low_energy else ""),
        when="现在/课后", feeling="先动一下，不要求变好", need="autonomy+competence", size="小步",
        eff_delta=2.0 if low_eff else 0.0)

    # 自己找的闲事：追剧/老电影/拼图/散步，不一定要有意义
    s = 12 + (12 if e < 55 else 0) + (8 if mood < 0 else 0) + (6 if not has_work else 0) - (10 if can_break else 0)
    add("leisure", "看两集剧/看部老电影/听歌发呆", "闲事", s,
        "不需要有意义，就是想过一下" + ("；电量低正好" if low_energy else ""),
        when="晚上", feeling="轻松、不费脑子", place="宿舍", need="autonomy", size="小步")

    # 给年糕/家里：想猫、想家的时候
    s = 8 + (20 if want_family else 0) + (6 if e >= 45 else 0)
    add("family", "给年糕挑点东西/给家里打个电话", "家人", s,
        "清单里记着年糕/家里" if want_family else "有一阵没顾上家里", when="晚上", feeling="心软一点",
        need="relatedness", size="小步")

    return sorted(cands, key=lambda x: (-x["score"], x["id"]))


def decide(session: str, day: datetime.date | str, now: datetime.datetime | None = None) -> dict:
    if isinstance(day, str):
        day = datetime.date.fromisoformat(day)
    now = now or datetime.datetime.combine(day, datetime.time(7, 0))
    snap = snapshot(session, day, now)
    cands = candidates(snap, day)
    rec = snap.get("recent_ids") or []
    for c in cands:
        if rec and c["id"] == rec[-1]:
            c["score"] = round(c["score"] - 18, 1); c["why"] += "；昨天已经做过，今天换一件"
        elif c["id"] in rec[-2:]:
            c["score"] = round(c["score"] - 8, 1)
    cands = sorted(cands, key=lambda x: (-x["score"], x["id"]))
    chosen = cands[0]
    mood_val = float((snap.get("mood") or {}).get("valence") or 0)
    mood_low = mood_val <= -0.25
    low = snap["energy"] == "低" or snap["energy_num"] < 40 or (mood_val <= -0.25 and snap["energy_num"] < 50)
    allow_outing = not (snap["energy_num"] < 42 or low)
    if low:
        # 崩/没电：先允许休息；底色低时行为激活也在池子里，不是只休息
        pool = [c for c in cands if c["id"] in ("rest", "leisure", "family", "activate")]
        chosen = pool[0] if pool else chosen
    elif mood_low:
        # 低情绪但电量还够：优先小而愉快/能启动的事，不硬推大任务，也不是只歇着
        pool = [c for c in cands if c["id"] in ("activate", "outing", "leisure", "social", "family", "rest")]
        chosen = pool[0] if pool else chosen
    elif not allow_outing and chosen["id"] == "outing":
        chosen = next(c for c in cands if c["id"] in ("rest", "leisure", "study", "studio"))
    alternatives = [c for c in cands if c["id"] != chosen["id"]][:3]
    nots = []
    if low:
        nots += ["不安排出门", "不硬磨画室", "不接新事", "只做一件小事，留半小时缓冲"]
    elif snap["energy_num"] < 50:
        nots += ["不接新单", "不排第二场", "留一小时缓冲，不把时间算太满"]
    if snap["money_tight"] or snap["flags"]["canvas_low"]:
        nots.append("不开新画/不乱花钱")
    if snap["flags"]["canvas_low"]:
        nots.append("画布只剩最后一张")
    if any("PPT" in t["what"] or "小组" in t["what"] for t in snap["tasks"]):
        nots.append("不拖小组分工")
    if not nots:
        nots.append("一天不排满，留一小时缓冲")
    elif not any("缓冲" in x for x in nots):
        nots.append("留一小时缓冲，不把时间算太满")
    nots = nots[:7]
    buffer_min = 30 if low else 60     # 计划谬误：给一天留 buffer，不把时间算太满
    fut = snap.get("future") or {}
    ps = fut.get("suggested") or {}
    ps_name = str(ps.get("name") or "")
    ps_names = [str(s.get("name") or "") for s in (fut.get("possible_selves") or [])
                if isinstance(s, dict) and s.get("id") != "not_sure" and s.get("name")]
    ps_all = "、".join(ps_names[:3]) or "考研/工作室接单/回家考编"
    last_exp = fut.get("last_explore_days")
    future_due = last_exp is None or last_exp >= 3
    want = _pick_want(snap["wants"], avoid=snap.get("recent_pick") or chosen["label"], low=low)
    if want and snap.get("wants"):
        pool = [w for w in snap["wants"] if str(w.get("text") or "") != snap.get("recent_pick")]
        if pool:
            # 自我一致：优先“自己想/价值认同”的，不把“应该做”排前面；按天轮换，不做 KPI
            try:
                from domain import wants as _wants_mod
                high = [w for w in pool if _wants_mod.concordance_of(w) >= 60]
                if high:
                    pool = high
                pool = sorted(pool, key=lambda w: (-_wants_mod.concordance_of(w), str(w.get("id") or "")))
            except Exception:
                pass
            want = pool[day.toordinal() % len(pool)]
    if low:
        self_pick = {"text": "今天想歇着/随便", "pick_id": "", "why": "电量低/心情低，不硬找有意义的事",
                     "if_then": "如果今天实在没电，就先躺着/打两把游戏，不自责；想动再动", "need": "autonomy"}
    elif want:
        cue = str(want.get("cue") or "")
        why = f"{want.get('why','')}（{cue}）" if cue else str(want.get("why") or "")
        if_then = ""
        try:
            from domain import wants as _wants_mod
            if_then = _wants_mod.if_then_for(want)
        except Exception:
            pass
        self_pick = {"text": str(want.get("text") or ""), "pick_id": str(want.get("id") or ""),
                     "why": why, "if_then": if_then or "如果今天有空，就先开个头，不用一次做完",
                     "need": str(want.get("need") or "autonomy"),
                     "self_concordance": int(want.get("self_concordance") or 80)}
    else:
        self_pick = {"text": "给自己留半小时发呆", "pick_id": "", "why": "不一定要有意义",
                     "if_then": "如果晚上没事，就先给自己留半小时发呆/听歌", "need": "autonomy"}
    future_step = ""
    if not low and future_due:
        nxt = fut.get("next") or []
        ps_next = {"kaoyan": "问学长/学姐考研的事", "baoyan": "问保研条件/绩点要求", "studio": "整理作品集/问接单的门路",
                   "kaobian": "查考编/教资的要求", "shixi": "看招聘要求/问实习"}.get(str(ps.get("id") or ""), "")
        base_step = ps_next or (nxt[0] if nxt else "问学长考研/实习的事")
        future_step = (f"先为「{ps_name}」做件小事：{base_step}（只是看看，还没定）" if ps_name else base_step)
    baseline = snap["mood"]
    fresh = snap.get("fresh_start") or {}
    needs = snap.get("needs") or {}
    rationale = (f"{baseline.get('label','底色平稳')}、电量{snap['energy']}；"
                 + (f"{snap['outing_days']} 天没出门；" if snap["outing_days"] is not None else "")
                 + ("画布只剩最后一张；" if snap["flags"]["canvas_low"] else "")
                 + ("钱紧；" if snap["money_tight"] else "")
                 + ("小组 PPT 快交；" if any("PPT" in t["what"] or "小组" in t["what"] for t in snap["tasks"]) else "")
                 + (f"需要：自主{needs['autonomy']}/胜任{needs['competence']}/归属{needs['relatedness']}；" if needs else "")
                 + (f"自我效能 {snap.get('self_efficacy', 50)}；" if snap.get("self_efficacy") is not None else "")
                 + (f"今天{fresh.get('marker')}，当个重新开始的小由头；" if fresh.get("active") else "")
                 + (f"以后还没定（{ps_all}都只是可能），先看看「{ps_name}」；" if (not low and ps_name and future_due) else "")
                 + ("今天允许崩/摆烂；" if low else "")
                 + (f"留 {buffer_min} 分钟缓冲，不把时间算太满；" if buffer_min else ""))
    return {
        "date": day.isoformat(), "chosen": chosen, "alternatives": alternatives, "not_today": nots,
        "self_pick": self_pick, "future_step": future_step, "allow_outing": allow_outing,
        "rationale": rationale.strip(), "mood": baseline, "energy": snap["energy"],
        "inventory": snap["inventory"], "tasks": snap["tasks"], "outing_days": snap["outing_days"],
        "candidates": cands[:6], "at": now.timestamp(),
        "needs": snap.get("needs") or {}, "self_efficacy": snap.get("self_efficacy", 50),
        "fresh_start": snap.get("fresh_start") or {}, "if_then": chosen.get("if_then", ""),
        "buffer_min": buffer_min, "possible_self": fut.get("suggested") or {},
    }


def save(session: str, dec: dict, outcome: str = "") -> None:
    """存当天决定 + 日志；顺带记下自我效能/需要/执行意图，便于第二天算成败与效能。"""
    from domain.memory import get_state, set_state
    try:
        set_state("agency_state", json.dumps(dec, ensure_ascii=False), session_id=session)
        log = _log_of(get_state(session))
        prev = next((x for x in log if isinstance(x, dict) and x.get("date") == dec.get("date")), {})
        chosen = dec.get("chosen") or {}
        sp = dec.get("self_pick") or {}
        entry = {"date": dec.get("date"), "chosen": chosen.get("label"), "id": chosen.get("id"),
                 "why": chosen.get("why"), "self_pick": sp.get("text"),
                 "not_today": dec.get("not_today"), "mood": (dec.get("mood") or {}).get("label"),
                 "energy": dec.get("energy"), "rationale": dec.get("rationale"),
                 "self_pick_id": sp.get("pick_id", ""), "if_then": dec.get("if_then") or chosen.get("if_then") or "",
                 "self_efficacy": dec.get("self_efficacy"), "needs": dec.get("needs"),
                 "fresh_start": bool((dec.get("fresh_start") or {}).get("active")),
                 "size": chosen.get("size", ""), "need": chosen.get("need", ""),
                 "possible_self": dec.get("possible_self") or {}}
        oc = str(outcome or dec.get("outcome") or prev.get("outcome") or "").strip()[:24]
        if oc:
            entry["outcome"] = oc
        if prev.get("outcome_note") and not entry.get("outcome_note"):
            entry["outcome_note"] = prev["outcome_note"]
        log = [x for x in log if isinstance(x, dict) and x.get("date") != dec.get("date")]
        log.append(entry)
        set_state("agency_log", json.dumps(log[-14:], ensure_ascii=False), session_id=session)
    except Exception:
        pass


def record_outcome(session: str, day: datetime.date | str, outcome: str, note: str = "") -> dict:
    """记下当天决定最后做成没有：做到/推进、卡住/搁置、或者就是休息。

    只记事实，不追责、不积分（Bandura 1977：成败经验影响自我效能；休息/摆烂不算失败）。
    """
    ds = day.isoformat() if isinstance(day, datetime.date) else str(day)
    outcome = (outcome or "").strip()[:24]
    if not outcome:
        return {}
    try:
        from domain.memory import get_state, set_state
        st = get_state(session)
        log = _log_of(st)
        hit = next((x for x in reversed(log) if x.get("date") == ds), None)
        if hit is None:
            hit = {"date": ds, "outcome": outcome}
            log.append(hit)
        else:
            hit["outcome"] = outcome
        if note:
            hit["outcome_note"] = (note or "").strip()[:60]
        log = log[-14:]
        set_state("agency_log", json.dumps(log, ensure_ascii=False), session_id=session)
        try:
            d = json.loads(st.get("agency_state") or "{}")
        except Exception:
            d = {}
        if isinstance(d, dict) and d.get("date") == ds:
            d["outcome"] = outcome
            if note:
                d["outcome_note"] = (note or "").strip()[:60]
            set_state("agency_state", json.dumps(d, ensure_ascii=False), session_id=session)
        return hit
    except Exception:
        return {}


def load(session: str, day: datetime.date | str) -> dict:
    ds = day.isoformat() if isinstance(day, datetime.date) else str(day)
    try:
        from domain.memory import get_state
        d = json.loads(get_state(session).get("agency_state") or "{}")
        return d if isinstance(d, dict) and d.get("date") == ds else {}
    except Exception:
        return {}


def from_plan(session: str, day: datetime.date | str) -> dict:
    """当天已经有日计划但没存 agency_state（例如今天才接上这套）：按实际过的补一份，别让 CLI/聊天跟实际打架。"""
    ds = day.isoformat() if isinstance(day, datetime.date) else str(day)
    try:
        from domain.memory import get_state
        st = get_state(session)
        if str(st.get("day_plan_day") or "") != ds:
            return {}
        p = json.loads(st.get("day_plan") or "{}")
    except Exception:
        return {}
    if not isinstance(p, dict) or not (p.get("morning") or p.get("afternoon") or p.get("evening")):
        return {}
    out = str(p.get("outing") or "").strip()
    chosen = ({"id": "outing", "label": out, "kind": "出门", "why": "今天实际出门了", "when": "今天", "feeling": "", "place": out}
              if out else {"id": "plan", "label": str(p.get("evening") or p.get("afternoon") or p.get("morning") or ""),
                           "kind": "当天", "why": "今天实际这么过", "when": "今天", "feeling": "", "place": ""})
    en = str(p.get("energy") or "正常")
    if en not in ("低", "正常", "高"):
        en = "正常"
    mlab = "底色平稳"
    try:
        from domain import emotion as _em
        mlab = str(_em.compute(session, datetime.datetime.combine(datetime.date.fromisoformat(ds), datetime.time(18, 0))).get("label") or mlab)
    except Exception:
        pass
    return {"date": ds, "chosen": chosen, "alternatives": [], "not_today": [], "source": "plan",
            "self_pick": {"text": str(p.get("self_pick") or ""), "pick_id": str(p.get("pick_id") or ""), "why": ""},
            "future_step": str(p.get("future") or ""), "allow_outing": bool(out),
            "rationale": f"今天已经这么过：{p.get('morning','')}；{p.get('afternoon','')}；{p.get('evening','')}。",
            "mood": {"label": mlab, "valence": 0.0}, "energy": en,
            "inventory": {}, "tasks": [], "outing_days": None, "candidates": [], "at": 0.0,
            # 新字段给默认空值，方便 dayplan/prompt 统一 .get()；from_plan 不重算需要/效能（不造假数据）
            "needs": {}, "self_efficacy": None, "if_then": "", "buffer_min": 0,
            "fresh_start": {"active": False, "markers": [], "marker": "", "note": ""}, "possible_self": {}}


def current(session: str, day: datetime.date | str) -> dict:
    """当天已存的决定；没有就按已有日计划补；都没有返回空（不替未来瞎决定）。"""
    d = load(session, day)
    if d:
        return d
    return from_plan(session, day)


def brief(dec: dict) -> str:
    if not dec:
        return ""
    c = dec.get("chosen") or {}
    alts = "；".join(f"{a.get('label')}（{a.get('why')}）" for a in (dec.get("alternatives") or [])[:2])
    nots = "；".join(dec.get("not_today") or [])
    sp = (dec.get("self_pick") or {}).get("text") or "自己留一点空白"
    ift = str(c.get("if_then") or "")
    return (f"今天她自己决定：{c.get('label','')}（{c.get('when','')}；因为 {c.get('why','')}）。"
            + (f"先做的一步：{ift}。" if ift else "")
            + f"自己找的小事：{sp}。备选：{alts or '没有'}。今天不：{nots or '排满'}。"
            f"底色：{(dec.get('mood') or {}).get('label','底色平稳')}；电量：{dec.get('energy','正常')}。")
