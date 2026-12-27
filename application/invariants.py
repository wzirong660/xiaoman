"""统一输出不变量：确定性后置校验（不调 LLM）。

所有出口（V3 reply/canary/非direct/主动/care/promise/bedtime）共用；返回 [{code, severity, detail}]。
只判断“是否与 Reality/上下文/最近出口/硬事实/边界冲突”；不负责改写（由 output_chain 做）。
"""
from __future__ import annotations

import re

from application import reality as R
from domain import topics

CLASS_CLAIM = ("刚下课", "下课了", "上完课", "下课回来", "已经下课", "没课", "今天没课", "不用上课", "不用去上课")
CLASS_OFF = ("在宿舍", "回宿舍", "在食堂", "食堂", "在画室", "画室", "改静物", "改画", "第三版静物", "刚吃完", "吃完饭")
CLASS_SLEEP = ("刚睡醒", "睡醒", "刚起", "刚醒", "赖床", "被窝", "窗帘", "床上", "在宿舍", "宿舍里", "窝着")
FAB_RE = re.compile(r"我(也|前两天|上次|以前|之前|刚刚|刚才|那天|有一次).{0,14}(看到|看见|见过|遇到|碰到)")
CLOSING_RE = re.compile(r"等下回|回头(?:聊|说|找你)|先忙|你忙你的|先这样|待会说|晚点说|记个笔记")
CLOSING_SELF_RE = re.compile(r"[？?]|我(?:这|正|刚|也|还|先|去|在)|正好|回头我")
META_PHRASE_RE = re.compile(r"先接着你的话|接住你的话|我接住你|按你说的|我明白你的感受|作为AI")
NEG_RE = re.compile(r"不是([^，。！？?！？]{1,8}?)(?:吗|嘛|啊|吧|么)[？?]?")
BOUNDARY = ("得看你自己", "可以高兴", "为啥一定要", "应该高兴", "你想多了", "别想太多", "不折腾吧", "先不接",
            "你不懂", "你必须", "你应该")
OPPS = ((("午饭", "中午饭", "中午"), ("今晚", "晚饭", "晚餐", "晚上", "晚间")),
        (("早饭", "早餐", "早上"), ("午饭", "晚饭", "今晚", "晚上", "中午")),
        (("晚饭", "晚餐"), ("午饭", "早饭", "早餐", "今早", "中午")),
        (("今天", "今日"), ("明天", "昨天")), (("明天",), ("今天", "昨天")), (("昨天",), ("今天", "明天")),
        (("早上",), ("晚上", "中午", "下午")), (("晚上",), ("早上", "中午", "下午")))
MAX_LEN = {"reply": 180, "canary": 140, "proactive": 45, "bedtime": 45, "care": 90, "promise": 90, "task": 90, "dev": 600}


def _v(code, detail="", severity="block"):
    return {"code": code, "severity": severity, "detail": str(detail)[:120]}


def _recent_texts(reality: dict, now_ts: float, within_min: float = 180.0) -> list[str]:
    """最近真实出口：普通出站按 at 时间窗（无 at 的离线回放保留）；主动按 90 分钟。"""
    out = []
    for x in (reality.get("recent_outbounds") or [])[-4:]:
        if not x.get("content"):
            continue
        at = x.get("at")
        if at is not None:
            try:
                if now_ts - float(at) > within_min * 60:
                    continue
            except Exception:
                pass
        out.append(x.get("content") or "")
    for p in (reality.get("recent_proactive") or [])[-3:]:
        try:
            if now_ts - float(p.get("at") or 0) <= 90 * 60:
                out.append(p.get("content") or "")
        except Exception:
            pass
    return [x for x in out if x]


def _short_answer_drift(out: str, his: str, ctx: list[dict] | None, recent: list[str]) -> str:
    """他回一个字/短词时，若上一句在问“啥馅/什么口味”，回复却把它扩成另一道菜（肉→炖肉）并编习俗，拦下。"""
    h = (his or "").strip()
    if not h or len(h) > 6 or re.search(r"[，。！？,.!?；;：:、\s]", h):
        return ""
    last_a = ""
    for x in reversed(ctx or []):
        if x.get("role") == "assistant" and str(x.get("content") or "").strip():
            last_a = str(x.get("content") or "").strip(); break
    if not last_a and recent:
        last_a = recent[-1]
    if not last_a:
        return ""
    if not re.search(r"(啥馅|什么馅|哪种馅|什么肉|啥肉|什么菜|啥菜|啥口味|什么口味|哪种)", last_a):
        return ""
    m = re.search(r"(炖|炒|煮|烧|蒸|煎|炸|烤|焖|拌)(肉|菜|蛋|鱼|虾|鸡|鸭|牛|羊|猪)", out or "")
    if not m:
        return ""
    token = m.group(0)
    if token in h or m.group(1) in (last_a + h):
        return ""
    return token


SELF_NO_EAT_RE = re.compile(r"(?:我|自己)[^。！？?？]{0,6}(?:没吃上|没吃饭|饿着|饿了一天)")
EAT_SELF_RE = re.compile(r"(?:我[^。！？]{0,8}(?:吃了|吃完|吃过|吃了一半|吃一半|在食堂吃)|吃了一半|吃一半搁|刚吃完|在食堂吃了)")
MEAL_KEY = {"中午": "lunch", "午饭": "lunch", "早上": "morning", "早饭": "morning", "晚上": "evening", "晚饭": "evening"}


def _self_meal_bad(out: str, ctx: list[dict] | None, reality: dict, recent: list[str]) -> str:
    """V4/V3 自述“没吃上/饿着”与她上一句/当天安排（吃过）矛盾时拦下（2026-12-22 冬至 V4 事故）。"""
    if not SELF_NO_EAT_RE.search(out or ""):
        return ""
    meal = next((w for w in MEAL_KEY if w in (out or "")), "")
    lines = [str(x.get("content") or "") for x in (ctx or []) if x.get("role") == "assistant"] + list(recent or [])
    for line in lines:
        if not EAT_SELF_RE.search(line):
            continue
        if not meal:
            return "自述没吃/饿着，与上一句吃过的说法矛盾"
        if any(w in line for w in MEAL_KEY):
            return "自述没吃/饿着，与上一句吃过的说法矛盾"
        if re.search(r"吃了一半|吃一半搁|刚吃完", line):
            return "自述没吃/饿着，与上一句吃过的说法矛盾"
    plan = reality.get("day_plan") if isinstance(reality, dict) else None
    if meal and isinstance(plan, dict):
        body = str(plan.get(MEAL_KEY[meal]) or "")
        if re.search(r"(?<!没)吃", body):
            return "自述没吃/饿着，与当天安排矛盾"
    return ""


def _shared(a: str, b: str) -> list[str]:
    sp = [w for w in topics.TOPIC_WORDS if w in a and w in b]
    bg = sorted(topics._content_bigrams(a) & topics._content_bigrams(b))
    return list(dict.fromkeys(sp + bg))


def check(text: str, reality: dict, his: str = "", context: list[dict] | None = None, kind: str = "reply") -> list[dict]:
    out = str(text or ""); h = str(his or ""); ctx = list(context if context is not None else (reality.get("context") or []))
    ctx_txt = "；".join(str(x.get("content") or "") for x in ctx[-4:])
    recent = _recent_texts(reality, _now_ts(reality))
    res: list[dict] = []
    is_reply = kind in ("reply", "canary")
    is_proactive = kind in ("proactive", "bedtime")
    # 形式
    if out.lstrip().startswith(("{", "[")) or '"weights_used"' in out or '"judgment"' in out:
        res.append(_v("raw_json"))
    ml = MAX_LEN.get(kind, 180)
    if len(out) > ml:
        res.append(_v("too_long", f"{len(out)}>{ml}"))
    if (out.count("？") + out.count("?")) >= 2:
        res.append(_v("multi_question", severity="warn"))
    if kind == "reply" and len(out.strip()) <= 2:
        res.append(_v("half_sentence", severity="warn"))
    # 硬事实/编造/边界
    ch = R.canon_hits(out)
    if ch:
        res.append(_v("canon", ",".join(ch)))
    if FAB_RE.search(out):
        res.append(_v("fabricated_experience"))
    # P2-6：“你应该/你必须”只在接决定类动词时算越界；“你应该多穿点”是关心，不拦
    b_words = [w for w in BOUNDARY if w not in ("你应该", "你必须")]
    if any(w in out for w in b_words) or re.search(r"你(?:应该|必须).{0,6}(?:分手|辞职|放弃|答应|拒绝|别去|别理|不去|选)", out):
        res.append(_v("boundary"))
    # 时间/餐（care/promise 引述原话不判餐；主动只判“晚安/白天”与未来，不按他上一句判餐）
    if kind in ("reply", "canary"):
        # P1-1：只有“他/上下文正在聊某顿饭”时才判餐错；不再无条件拦 11–17 点的“晚上/今晚”
        explicit_meal = R.ctx_meal(ctx, h) or R.text_mentions_meal(h)
        meal = explicit_meal or R.meal_hint(h, ctx, _now_dt(reality))
        if explicit_meal and R.meal_opposite(meal, out) and not R.meal_opposite(meal, h):
            res.append(_v("time_meal", f"{meal}→错成相反餐"))
        if (("早饭" in out or "早餐" in out) and _hour(reality) >= 11
                and not any(w in h + ctx_txt for w in ("早饭", "早餐", "早上"))):
            res.append(_v("time_meal", "午后问早饭"))
    if is_proactive and ("晚安" in out or "先睡" in out or "去躺" in out) and _hour(reality) < 17:
        res.append(_v("time_meal", "白天说晚安/先睡"))
    # 课表/地点（care/promise 引述原话不判）
    cls = None if "class" in (reality.get("degraded") or []) else reality.get("class")
    if "class" in (reality.get("degraded") or []):
        pass
    elif cls and not is_proactive and is_reply:
        # P1-2：上课时“在画室/改静物/食堂/刚吃完”可能是真话；只拦宿舍/睡醒/刚下课等明显冲突
        in_class_bad = CLASS_CLAIM + CLASS_SLEEP + ("回宿舍", "在宿舍", "宿舍里")
        if any(w in out for w in in_class_bad):
            res.append(_v("class_place", f"在上{cls.get('name')}课却说宿舍/睡醒/下课"))
    elif cls and is_proactive:
        if any(w in out for w in CLASS_SLEEP) or any(w in out for w in ("刚下课", "没课", "今天没课")):
            res.append(_v("class_place", f"在上{cls.get('name')}课却说宿舍/睡醒/下课"))
    elif not cls:
        if any(w in out for w in ("在上课", "正在上", "上课中", "摸鱼", "课中")):
            res.append(_v("class_place", "没课却说在上课"))
        act = str(reality.get("activity") or "")
        # 只有明确知道此刻在宿舍/睡/食堂/教室（且不是画）时，才判“在画室/正画着”穿帮；activity 空/普通不判（避免误伤）
        # 只抓“此刻在画室/正改静物”的当下陈述；过去/计划（“上午…晚上改静物”）不算穿帮
        if any(w in out for w in ("在画室", "在改静物", "正改静物", "正画着")) \
                and any(w in act for w in ("宿舍", "睡", "赖床", "食堂", "吃饭", "教室", "课")) \
                and not any(w in act for w in ("画", "素描", "油画")):
            res.append(_v("class_place", f"此刻在{act}却说在画室/正画着"))
    # 短回答归位（只 reply/canary）：上一句问“啥馅”，他回“肉”=肉馅；不能接成“炖肉”/另起一道菜
    if is_reply:
        drift = _short_answer_drift(out, h, ctx, recent)
        if drift:
            res.append(_v("short_answer", f"短回答被扩成另一道菜：{drift}"))
    # 他在收尾/说“等下回你/先忙/记个笔记”时，别补自己的事/追问（V3 通用加戏）
    if is_reply and CLOSING_RE.search(h):
        if CLOSING_SELF_RE.search(out):
            res.append(_v("closing", "他在收尾，回复仍补自己的事/追问"))
    if is_reply and META_PHRASE_RE.search(out):
        res.append(_v("meta_phrase", "元话/心理咨询腔"))
    # 自述没吃/饿着 与 她刚说吃过/当天安排矛盾（V4/V3 共查）
    if is_reply:
        sm = _self_meal_bad(out, ctx, reality, recent)
        if sm:
            res.append(_v("self_meal", sm))
    # 反问/确认“不是X吗”=X（只 reply/canary）
    m = NEG_RE.search(h) if is_reply else None
    if m:
        x = m.group(1).strip()
        flip = any(any(w in x or x in w for w in a) and any(w in out for w in b) for a, b in OPPS)
        deny = ("不是" + x in out) or (x in out and any(w in out for w in ("不是", "哪是", "怎么会是", "才不是")))
        if flip or deny:
            res.append(_v("negation", f"不是{x}吗 被反接"))
    # 刚回/刚做：her_action 已过期却“刚…”
    if is_reply and not reality.get("her_action") and re.search(r"刚(回宿舍|回寝室|回画室|到宿舍|到食堂|打完饭|洗好澡)", out):
        res.append(_v("stale_action", "her_action 已过期"))
    # 复述最近出口/主动（只 reply/canary；主动用下面的 proactive 检查）
    if is_reply and not any(w in h for w in ("刚才", "你刚", "重复", "又说", "不是说了", "说过了")):
        for r in recent:
            if r.strip() == out.strip() and len(out.strip()) >= 4:
                res.append(_v("repeat_recent", "整句重复")); break
            spec = [w for w in topics.TOPIC_WORDS if w in out and w in r]
            bg = _shared(out, r)
            # P1-3：单个高频词（食堂/雨/桌子…）只 warn；≥2 个具体词或 bigram≥3 才 block
            if len(spec) >= 2 or len(bg) >= 3:
                res.append(_v("repeat_recent", "；".join((spec or bg)[:4]))); break
            if spec or len(bg) >= 2:
                res.append(_v("repeat_recent", "单点重合：" + "；".join((spec or bg)[:2]), "warn"))
    # 重复“早”（只 reply/canary）
    if is_reply and out.lstrip().startswith(("早", "早安", "早上好")) and not any(w in h for w in ("早", "早安", "早上好")):
        if any(str(x).lstrip().startswith(("早", "早安", "早上好")) for x in recent):
            res.append(_v("greeting_repeat"))
    # 主动：主题/未来时段/画画轮换
    if is_proactive:
        rp = [str(p.get("content") or "") for p in (reality.get("recent_proactive") or [])[-5:] if p.get("content")]
        if rp:
            hit = topics.proactive_repeat_terms(rp, out)
            if hit:
                res.append(_v("repeat_proactive", "、".join(hit[:4])))
            try:
                if topics.proactive_needs_nonpaint(rp, out):
                    res.append(_v("paint_repeat"))
            except Exception:
                pass
        try:
            fut = topics.future_plan_terms(reality.get("day_plan") or {}, _now_dt(reality), draft=out)
            if fut:
                res.append(_v("future_plan", "、".join(fut[:4])))
        except Exception:
            pass
    # 去重
    seen = set(); uniq = []
    for x in res:
        k = (x["code"], x["detail"])
        if k not in seen:
            seen.add(k); uniq.append(x)
    return uniq


def blocking(vs) -> list[dict]:
    return [x for x in (vs or []) if x.get("severity") == "block"]


def summary(vs) -> str:
    return ",".join(dict.fromkeys(x["code"] for x in (vs or [])))


def _now_dt(reality: dict):
    import datetime
    try:
        return datetime.datetime.fromisoformat(str(reality.get("now")))
    except Exception:
        return datetime.datetime.now()


def _now_ts(reality: dict) -> float:
    return _now_dt(reality).timestamp()


def _hour(reality: dict) -> float:
    try:
        return float(reality.get("hour"))
    except Exception:
        return float(_now_dt(reality).hour)
