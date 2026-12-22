"""她的情绪：评价 → 核心情感（效价/唤醒）→ 调节/应对倾向；不是随机标签。

论文依据（真实文献；DOI 已核对）：
- 评价理论：Ortony, Clore & Collins (1988). The Cognitive Structure of Emotions. Cambridge University
  Press. doi:10.1017/CBO9780511571299；Scherer (2001). Appraisal considered as a process of multilevel
  sequential checking. In Appraisal Processes in Emotion (pp. 92–120). Oxford University Press.
  doi:10.1093/oso/9780195130072.003.0005；Lazarus (1991). Emotion and Adaptation. Oxford University Press.
  doi:10.1093/oso/9780195069945.001.0001
  → 这里落成几个可测的评价维度：目标阻碍(load：主题/低电量/关系降温)、掌控感(control)、
    应对倾向(coping)；不是“开心/不开心”一个轴。
- 核心情感：Russell (1980). A circumplex model of affect. Journal of Personality and Social Psychology,
  39(6), 1161–1178. doi:10.1037/h0077714
  → 效价 valence × 唤醒 arousal 两维；arousal/control/intensity 都是 0–100 工程近似。
- 情绪调节：Gross (1998). The emerging field of emotion regulation: An integrative review.
  Review of General Psychology, 2(3), 271–299. doi:10.1037/1089-2680.2.3.271
  → coping 是“想找人说/想自己待/想摆烂/想出去走走”等调节倾向；不硬拦她的表达。
- 情绪惯性/恢复：Kuppens, Oravecz & Tuerlinckx (2010). Feelings change: accounting for individual
  differences in the temporal dynamics of affect. Journal of Personality and Social Psychology,
  99(6), 1042–1060. doi:10.1037/a0020962
  → 同一天多次调用时，上一份 emotion_state 的残差按时间衰减（负性情绪惯性更久），
    不会一换计划就立刻变脸；隔得越久越接近今天的评价。
- 压力负荷：McEwen (1998). Protective and damaging effects of stress mediators. New England Journal
  of Medicine, 338(3), 171–179. doi:10.1056/NEJM199801153380307
  → load 是“压力负荷”的工程近似；高负荷才允许崩/想躲。

私人版优先「像人」：允许高兴、闷、委屈、受伤、绷不住（想哭/想躲）、轻松；不是每句都稳定、懂事、
先接住他。情绪有来由（被老师挑刺/小组拖/江滩/奶茶/他嫌她管太多），可以说，也可以不说；
可以崩，也可以缓过来。只影响提示词与状态，不硬拦她的表达。工程近似，不是临床量表。
"""
from __future__ import annotations
import datetime, json, math

NEG = ("挑刺", "批评", "当众", "擦掉", "重来", "吵", "争执", "没人", "不回", "拖", "催", "期末",
       "挂", "钱", "涨价", "没睡", "熬夜", "凉", "咸", "堵", "烦", "委屈", "崩", "累", "被说")
POS = ("江滩", "日落", "江边", "奶茶", "阿禾", "火锅", "静物", "顺眼", "完成", "交稿", "交作业",
       "评图", "学长", "橘子", "猫", "年糕", "笑", "轻松", "喜欢", "好吃", "逛", "买", "夸")
RELAX = ("江滩", "日落", "江边", "散步", "遛狗", "歇", "躺", "游戏", "追剧", "放空", "什么都不想", "逛", "橘子")
# 同一件事可能在 morning/mood/events 里重复写；按“主题”去重，别把一次挑刺算三遍
NEG_THEMES = {
    "criticism": ("挑刺", "批评", "当众", "擦掉", "重来", "被说", "说背景", "说形不准"),
    "group": ("小组", "没人回", "没人理", "拖了", "催", "分工", "组队"),
    "money": ("钱", "涨价", "贵", "画布快用完"),
    "sleep": ("没睡", "熬夜", "失眠"),
    "exam": ("期末", "作业", "挂", "复习"),
    "conflict": ("吵", "争执", "别扭"),
}
CAUSE_LABEL = {"criticism": "被老师挑刺", "group": "小组拖着没人回", "money": "钱紧", "sleep": "没睡好",
               "exam": "期末/作业压着", "conflict": "跟人闹了点别扭"}
# 评价 → 状态标签（阈值沿用旧模型，保证 test_emotion 的 label/load/can_breakdown 断言不变）
NEED_BY_LABEL = {
    "有点受伤": "想安静一会儿；不想再解释",
    "绷不住": "想被接住，也想躲一会儿；不想讲道理",
    "闷/委屈": "想有人问一句今天怎么了；不想被催着好起来",
    "闷，但松了点": "今天有点事压着，但缓过来一点；想讲松下来的那一下",
    "有点轻松": "想讲今天松下来的那一下；不用被安排",
    "心情不错": "想主动讲自己的事",
    "没电/累": "想歇着，不想做决定",
    "平常/还行": "没什么特别的；想聊就聊",
}
FRESH_VALENCE = {"有点受伤": -0.55, "绷不住": -0.8, "闷/委屈": -0.35, "闷，但松了点": 0.1,
                 "有点轻松": 0.5, "心情不错": 0.6, "没电/累": -0.3, "平常/还行": 0.0}

# 情绪惯性（Kuppens et al., 2010 的工程近似）：同一天上一份状态的权重按时间指数衰减
INERTIA_MAX = 0.85            # 再强也给新评价留 15%，避免“永远出不来”
INERTIA_WINDOW_MIN = 8 * 60   # 超过 8 小时不再算“同一天的情绪惯性”
NEG_INERTIA_TAU_MIN = 120.0   # 负性情绪更黏：特征衰减 120 分钟
POS_INERTIA_TAU_MIN = 75.0    # 正性/轻松恢复更快：特征衰减 75 分钟


def _plan(session: str, now: datetime.datetime) -> dict:
    try:
        from domain.memory import get_state
        st = get_state(session)
        if str(st.get("day_plan_day") or "") != now.date().isoformat():
            return {}
        p = json.loads(st.get("day_plan") or "{}")
        return p if isinstance(p, dict) else {}
    except Exception:
        return {}


def _bits(plan: dict) -> list[str]:
    out = []
    for k in ("morning", "afternoon", "evening", "note", "mood", "campus", "self_pick", "outing", "future"):
        v = str(plan.get(k) or "").strip()
        if v:
            out.append(v)
    for e in (plan.get("events") or []):
        if isinstance(e, str) and e.strip():
            out.append(e.strip())
    return out


def _clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(x)))


def _arousal_of(themes: list[str], e: int, relax: bool, pos: list[str], neg: list[str], cool: bool) -> float:
    """唤醒（Russell 的 arousal，0–100）：主题越多/越冲突/越受伤越高；松弛与低电量会压下去。"""
    a = 46.0
    a += len(themes) * 7.0
    if cool:
        a += 10.0
    if any(t in ("criticism", "conflict", "exam") for t in themes):
        a += 6.0
    if neg:
        a += 4.0
    if relax:
        a -= 12.0
    if pos and not neg:
        a += 5.0
    a -= max(0.0, 50.0 - e) * 0.35
    if e < 35:
        a -= 16.0
    return round(_clamp(a), 1)


def _control_of(themes: list[str], e: int, relax: bool, pos: list[str], neg: list[str], cool: bool,
                self_pick: bool) -> float:
    """掌控感（Scherer/Lazarus 的 control/coping potential，0–100）：事情越堆/越伤/越没电越低。"""
    c = 62.0
    c -= len(themes) * 6.0
    if cool:
        c -= 18.0
    c -= max(0.0, 50.0 - e) * 0.6
    if "money" in themes:
        c -= 8.0
    if "group" in themes:
        c -= 5.0
    if "exam" in themes:
        c -= 7.0
    if "conflict" in themes:
        c -= 5.0
    if relax:
        c += 10.0
    if pos and not neg:
        c += 8.0
    if self_pick:
        c += 4.0
    c = _clamp(c)
    if cool:
        c = min(c, 30.0)   # 他刚嫌她管太多：再松弛也先觉得使不上劲
    return round(c, 1)


def _coping_of(load: float, control: float, e: int, relax: bool, cool: bool, pos: list[str], neg: list[str]) -> str:
    """应对/调节倾向（Gross 1998 的工程近似）：想找人说/想自己待/想摆烂/想出去走走。"""
    if cool:
        return "想自己待一会儿，不想解释"
    if control < 35 and e < 45:
        return "想摆烂/想先躲一会儿，不想硬撑"
    if load >= 60:
        return "想找人说，也想先躲一会儿"
    if load >= 40:
        return "想自己待着，也想有人问一句"
    if relax and load >= 12:
        return "想出去走走，讲一讲松下来的那一下"
    if relax:
        return "想出去走走，或讲讲松下来的那一下"
    if pos and not neg:
        return "想找人说，讲今天顺的那一下"
    if e < 35:
        return "想摆烂/想歇着，不想做决定"
    return "想随便聊聊，或自己待着都行"


def _label_for(load: float, relax: bool, cool: bool, themes: list[str], pos: list[str], neg: list[str],
               e: int, valence: float) -> tuple[str, bool]:
    """由（可能带惯性的）负荷/效价/电量给出标签与“能不能崩”。顺序与旧模型一致。"""
    if cool:
        return "有点受伤", False
    if load >= 60:
        return "绷不住", True
    if load >= 40:
        return "闷/委屈", True
    if relax and (themes or load >= 12):
        return "闷，但松了点", False
    if relax:
        return "有点轻松", False
    if pos and not neg:
        return "心情不错", False
    if e < 35:
        return "没电/累", False
    if valence <= -0.25:
        return "闷/委屈", True
    return "平常/还行", False


def _prev_emotion(session: str) -> dict:
    try:
        from domain.memory import get_state
        raw = (get_state(session) or {}).get("emotion_state")
        obj = json.loads(raw) if isinstance(raw, str) else raw
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _appraise(session: str, now: datetime.datetime) -> dict:
    """纯评价：今天的事 + 身体电量 + 关系降温 → 目标阻碍/掌控/唤醒/强度/应对倾向。"""
    plan = _plan(session, now)
    bits = _bits(plan)
    text = "；".join(bits)
    themes = []
    for name, keys in NEG_THEMES.items():
        if any(any(w in b for w in keys) for b in bits):
            themes.append(name)
    if not themes and any(any(w in b for w in ("烦", "委屈", "崩", "累")) for b in bits):
        themes.append("generic")
    neg = [b[:28] for b in bits if any(w in b for w in NEG)]
    pos = [b[:28] for b in bits if any(w in b for w in POS)]
    neg = list(dict.fromkeys(neg)); pos = list(dict.fromkeys(pos))
    relax = any(any(w in str(plan.get(k) or "") for w in RELAX) for k in ("outing", "self_pick", "evening")) or any(w in text for w in ("江滩", "日落", "江边", "放空", "什么都不想"))
    e = 60
    try:
        from domain import energy as _energy
        e = int(_energy.predict(session, now).get("energy", 60))
    except Exception:
        pass
    cool = {}
    try:
        from domain import cooling as _cool
        cool = _cool.active(session, now.timestamp()) or {}
    except Exception:
        pass
    cool_flag = bool(cool)
    load = len(themes) * 15 + max(0, 50 - e) * 0.9 + (14 if cool_flag else 0)
    load = round(min(100.0, load), 1)
    cause = "；".join(CAUSE_LABEL.get(t, "有点烦") for t in themes[:3])
    _rel = ""
    if relax:
        _all = text
        if "江滩" in _all or "江边" in _all:
            _rel = "去了江滩"
        elif "奶茶" in _all:
            _rel = "喝了奶茶"
        elif "追剧" in _all or "刷剧" in _all or "剧" in _all:
            _rel = "追了会儿剧"
        elif "歇" in _all or "躺" in _all or "补觉" in _all:
            _rel = "回宿舍歇了会儿"
        elif "游戏" in _all or "开黑" in _all:
            _rel = "打了会儿游戏"
        elif "逛" in _all or "出门" in _all:
            _rel = "出去逛了逛"
        else:
            _rel = "缓了一下"
        cause = (cause + "；" if cause else "") + f"后来{_rel}，松了点"
    if cool_flag:
        cause = "他刚嫌我管太多/像老妈子；想退半步"
    self_pick = bool(str(plan.get("self_pick") or "").strip())
    arousal = _arousal_of(themes, e, relax, pos, neg, cool_flag)
    control = _control_of(themes, e, relax, pos, neg, cool_flag, self_pick)
    # 新版评价只看标签分支；惯性混合后才用 valence 做滞回兜底，所以这里传 0.0
    label, can_break = _label_for(load, relax, cool_flag, themes, pos, neg, e, 0.0)
    valence = FRESH_VALENCE.get(label, 0.0)
    intensity = round(_clamp(0.42 * load + 0.38 * arousal + 25.0 * abs(valence) + (6.0 if cool_flag else 0.0)), 1)
    coping = _coping_of(load, control, e, relax, cool_flag, pos, neg)
    return {"label": label, "valence": valence, "load": load, "can_breakdown": can_break,
            "relax": relax, "cause": cause, "need": _need_for(label, _rel), "energy": e,
            "relax_src": _rel,
            "themes": themes, "date": now.date().isoformat(), "at": now.timestamp(),
            "neg": neg[:4], "pos": pos[:4],
            "arousal": arousal, "control": control, "intensity": intensity, "coping": coping,
            "inertia": 0.0, "_cool": cool_flag}


def _with_inertia(target: dict, prev: dict, now: datetime.datetime) -> dict:
    """同一天的情绪惯性/衰减（Kuppens et al., 2010 工程近似）：上一份状态按时间权重混入。"""
    if not prev:
        return target
    try:
        same_day = str(prev.get("date") or "") == target["date"]
        prev_at = float(prev.get("at") or 0.0)
        gap = (now.timestamp() - prev_at) / 60.0
    except Exception:
        return target
    if not same_day or prev_at <= 0 or gap < 0 or gap > INERTIA_WINDOW_MIN:
        return target
    try:
        prev_v = float(prev.get("valence") or 0.0)
    except Exception:
        prev_v = 0.0
    tau = NEG_INERTIA_TAU_MIN if prev_v < 0 else POS_INERTIA_TAU_MIN
    w = min(INERTIA_MAX, math.exp(-gap / tau))
    if w < 0.02:
        return target
    out = dict(target)
    for k in ("valence", "load", "arousal", "control", "intensity"):
        try:
            pv = float(prev.get(k))
        except Exception:
            continue
        out[k] = round(w * pv + (1.0 - w) * float(target[k]), 2)
    out["inertia"] = round(w, 3)
    cool_flag = bool(target.get("_cool"))
    if cool_flag:
        out["valence"] = min(out["valence"], float(target["valence"]))   # 受伤时不能因惯性变正
        out["control"] = min(out["control"], float(target["control"]))   # 受伤时不能因惯性觉得掌控高
    label, can_break = _label_for(out["load"], target["relax"], cool_flag, target["themes"],
                                  target["pos"], target["neg"], target["energy"], out["valence"])
    out["label"] = label
    out["can_breakdown"] = can_break
    out["need"] = _need_for(label, str(target.get("relax_src") or "")) or target.get("need", "")
    out["coping"] = _coping_of(out["load"], out["control"], target["energy"], target["relax"],
                               cool_flag, target["pos"], target["neg"])
    if not cool_flag and label != target["label"] and "还没缓过来" not in target["cause"]:
        out["cause"] = (target["cause"] + "（还没缓过来）") if target["cause"] else "还没缓过来"
    return out


def _need_for(label: str, relax_src: str = "") -> str:
    """“闷，但松了点”的 need 要跟着实际放松来源走，不能写死江边/奶茶。"""
    if label == "闷，但松了点" and relax_src:
        return f"今天有点事压着，但{relax_src}缓过来一点；想讲松下来的那一下"
    return NEED_BY_LABEL.get(label, "")


def compute(session: str, now: datetime.datetime | None = None) -> dict:
    now = now or datetime.datetime.now()
    target = _appraise(session, now)
    prev = _prev_emotion(session)
    out = _with_inertia(target, prev, now)
    out.pop("_cool", None)
    return out


def current(session: str, now: datetime.datetime | None = None) -> dict:
    now = now or datetime.datetime.now()
    em = compute(session, now)
    try:
        from domain.memory import get_state, set_state
        st = get_state(session)
        try:
            hist = json.loads(st.get("emotion_history") or "[]")
        except Exception:
            hist = []
        if not isinstance(hist, list):
            hist = []
        hist = [h for h in hist if isinstance(h, dict) and h.get("date") != em["date"]]
        hist.append({"date": em["date"], "at": em["at"], "label": em["label"], "valence": em["valence"],
                     "load": em["load"], "can_breakdown": em["can_breakdown"], "relax": em["relax"],
                     "arousal": em["arousal"], "control": em["control"], "intensity": em["intensity"],
                     "coping": em["coping"]})
        hist = hist[-21:]
        set_state("emotion_state", json.dumps(em, ensure_ascii=False), session_id=session)
        set_state("emotion_history", json.dumps(hist, ensure_ascii=False), session_id=session)
    except Exception:
        pass
    return em


def baseline(session: str, now: datetime.datetime | None = None) -> dict:
    """心情底色：前几天的情绪 + 最近日记，不是今天这一件事。"""
    now = now or datetime.datetime.now()
    try:
        from domain.memory import get_state
        st = get_state(session)
    except Exception:
        st = {}
    vals = []
    try:
        hist = json.loads(st.get("emotion_history") or "[]")
        prev = [h for h in hist if isinstance(h, dict) and str(h.get("date") or "") < now.date().isoformat()]
        vals += [float(h.get("valence") or 0) for h in prev[-5:]]
    except Exception:
        pass
    diary_vals = []
    try:
        life = json.loads(st.get("life_days") or "{}")
        for k in sorted(life)[-3:]:
            txt = str(life[k] or "")
            neg = sum(1 for w in NEG if w in txt)
            pos = sum(1 for w in POS if w in txt)
            diary_vals.append(max(-1.0, min(1.0, (pos - neg) * 0.25)))
    except Exception:
        pass
    if vals:
        v = sum(vals) / len(vals)
    elif diary_vals:
        v = sum(diary_vals) / len(diary_vals)
    else:
        v = 0.0
    if diary_vals and vals:
        v = v * 0.65 + (sum(diary_vals) / len(diary_vals)) * 0.35
    if v <= -0.25:
        label = "底色偏低"
    elif v >= 0.25:
        label = "底色偏松"
    else:
        label = "底色平稳"
    return {"label": label, "valence": round(v, 2), "n": len(vals), "diary_n": len(diary_vals)}


def _arousal_word(arousal: float) -> str:
    if arousal >= 75:
        return "绷得很紧"
    if arousal >= 60:
        return "有点提着劲"
    if arousal >= 42:
        return "不紧不慢"
    if arousal >= 25:
        return "松下来"
    return "没劲、发沉"


def _control_word(control: float) -> str:
    if control >= 70:
        return "心里有底"
    if control >= 50:
        return "还算能拿住"
    if control >= 35:
        return "有点拿不准"
    return "使不上劲"


def text(em: dict | None) -> str:
    """给提示词的一小段：来由 + 现在的劲/掌控/想怎么处理；不报数值。"""
    if not em:
        return ""
    em = em or {}
    cause = str(em.get("cause") or "今天没什么大事")
    try:
        arousal = float(em.get("arousal", 45))
    except Exception:
        arousal = 45.0
    try:
        control = float(em.get("control", 55))
    except Exception:
        control = 55.0
    coping = str(em.get("coping") or "").strip()
    s = f"情绪：{em.get('label','平常')}（来由：{cause}）。"
    s += f"现在的劲：{_arousal_word(arousal)}；掌控：{_control_word(control)}"
    if coping:
        s += f"；想怎么处理：{coping}"
    s += "。"
    if em.get("can_breakdown"):
        s += ("今天堆得有点多：允许崩、想哭、想躲、说话冲；不用立刻讲道理或被哄好；也可以直接说“我今天不想撑了”。"
              "这轮他要是也难受，不用硬接；可以先照顾自己，直说“我现在接不住，晚点听你说”。")
    elif em.get("relax") and em.get("label") != "有点受伤":
        s += "现在偏松：可以讲今天舒服的那一下，不用围着他转或听安排。"
    else:
        s += "可以说，也可以不说；不用每句都稳定、懂事、先接住他。"
    return s
