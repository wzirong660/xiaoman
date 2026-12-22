"""一次对话的编排：状态 → 安全/检索 → 提示词 → 模型 → 输出/审稿 → 持久化 → 关系推进 → trace。"""
from __future__ import annotations
import datetime, json, os, re, time
from pathlib import Path
from infrastructure.bootstrap import configure
configure()
from domain.prompt import build
from domain import prompt as prompt_mod
from domain.router import mode
from domain.output import shape, shape_info
from domain.polish import polish
from domain.review import review
from domain.guard import sanitize, issues as guard_issues, prox_hits, strip_prox
from infrastructure.llm import chat as llm_chat, set_context as llm_context, default_provider
from domain.soft_rewrite import apply as soft_apply
from domain.relationship import tick as relationship_tick
from domain import memory, safety, flags
from infrastructure.vision import analyze as vision_analyze
from domain.memory import get_state, stage_now, recent_messages
from infrastructure.tools import run as run_tools
from domain import profiles
from domain.auto_memory import remember as auto_remember
from domain.care import maybe_schedule as care_schedule
from domain.promise import maybe_schedule as promise_schedule
from domain import decision as decision_mod
from domain import sleep as sleep_mod
from domain.tasks import add_task

D = Path(__file__).resolve().parents[1]
MESSAGE_ARCHIVE_KEEP = 200
DIRECT_MAX_TOKENS = 300      # 终稿直出不需要长草稿：shape 最多也只送 180 字
DRAFT_MAX_TOKENS = 700
SAFE_FALLBACKS = {
    "emotional": ("我在听，你慢慢说。", "这事挺重的，你先说重点。"),
    "planning": ("我现在说不准。", "这事我得再看看。"),
    "daily": ("嗯，你说。", "我在。"),
}
# 罐头短句不是"答完就关门"，别拿它去触发重生成（尤其模型已经挂了的时候）
_SAFE_REPLY_SET = frozenset(x for _opts in SAFE_FALLBACKS.values() for x in _opts)


class DuplicateTurn(Exception):
    """同一个 request_id 还在处理中。"""


def _trace_path():
    return D / "traces" / f"{time.strftime('%Y-%m-%d')}.jsonl"


def _is_image_meta(h) -> bool:
    try:
        import json as _json
        return bool((_json.loads(h.get("meta") or "{}") or {}).get("image"))
    except Exception:
        return False


def _clean_history(history, limit: int = 20):
    out = []
    for h in history or []:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant") and isinstance(h.get("content"), str):
            content = h["content"].strip()
            if content:
                out.append({"role": h["role"], "content": content[:2000]})
    return out[-limit:]


def _fallback_reply(m: str, his: str, request_id: str) -> str:
    opts = SAFE_FALLBACKS.get(m, SAFE_FALLBACKS["daily"])
    key = request_id or his or ""
    return opts[sum(ord(c) for c in key) % len(opts)]


def _gate(out: str, m: str, his: str, request_id: str):
    """出站硬闸门：确定性、不花钱，direct 也过。

    她是说出口的一方，走 classify_outbound：明确自伤/越界整条换安全短句
    （这类不能只删半句）；入向的含糊危机/crisis_check 路径出站不跑。
    暗示线下碰面的只剔掉那一小句，其余原话保留——整条丢弃会把好回复变成冷罐头；
    书面词上游 sanitize 已经替换过，这里只报告不拦。
    """
    out = (out or "").replace("还没想死", "还没想好")
    kind = safety.classify_outbound(out, his=his)
    issues = guard_issues(out)
    if kind:
        return _fallback_reply(m, his, request_id), {"blocked": True, "safety": kind, "guard": issues}
    if prox_hits(out):
        kept = strip_prox(out)
        final = kept or _fallback_reply(m, his, request_id)
        return final, {"blocked": True, "safety": "", "guard": issues}
    return out, {"blocked": False, "safety": "", "guard": issues}


COMFORT_WORDS = decision_mod.COMFORT_WORDS   # 唯一出处在 domain.decision，和 plan() 共用一套
COMFORT_REPLY = ("我在", "别", "不是", "没有", "心疼", "陪", "在呢", "慢慢", "先别", "撑着",
                 "接不住", "晚点", "等我", "现在不行", "缓")

COMFORT_NUDGE = ("（他这句是在说自己的难受，你刚才只问了，没接住。重写：先给一句确定感——"
                 "“我在/听着呢/先别急着回/别硬撑”这种；只有他说自己不好（没用/废物/讨厌自己）才用“别这么说/不是”；"
                 "再说一句你的反应，最多问一个。只输出改好的那句。）")


def _his_feeling(t: str) -> bool:
    """只有在说"他自己"难受时才算需要安抚；判定逻辑在 domain.decision.his_feeling。"""
    return decision_mod.his_feeling(t)


import threading
_REWRITE_CTX = threading.local()


def _reset_rewrite_failures():
    _REWRITE_CTX.items = []


def _rewrite_log_path() -> Path:
    import os
    return Path(os.environ.get("XIAOMAN_REWRITE_LOG") or (D / "logs" / "rewrite-failures.jsonl"))


def _note_rewrite_failure(reason: str, nudge: str):
    item = {"at": time.time(), "reason": reason, "nudge": (nudge or "")[:40]}
    try:
        items = getattr(_REWRITE_CTX, "items", None)
        if items is None:
            items = _REWRITE_CTX.items = []
        items.append(item)
    except Exception:
        pass
    try:
        path = _rewrite_log_path(); path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _take_rewrite_failures() -> list[dict]:
    items = list(getattr(_REWRITE_CTX, "items", "") or [])
    _REWRITE_CTX.items = []
    return items


def _rewrite(msgs, out: str, nudge: str, provider: str) -> str:
    """带着"她刚写的那句"重写。

    六道 fix 以前都只发 msgs + nudge，草稿从未进上下文，nudge 里那句"把上面那句重写"
    在模型视角指向的是**他说的话**——所以那不是重写而是盲重生成，六道之间互相覆盖，
    改完还可能把触发它的那个毛病再生成一遍。
    """
    ask = f"你刚才写的是：{out}\n{nudge}"
    try:
        again = llm_chat(list(msgs) + [{"role": "user", "content": ask}],
                         provider=provider, max_tokens=160, temperature=0.85)
        shaped, _ = shape_info(sanitize(again or ""))
        if not (shaped and shaped.strip()):
            _note_rewrite_failure("sanitized_empty", nudge)
            return ""
        return shaped.strip()
    except Exception:
        _note_rewrite_failure("exception", nudge)
        return ""


CLASS_CLAIM = ("刚下课", "下课了", "上完课", "下课回来", "已经下课", "没课", "今天没课", "不用上课", "不用去上课")
CLASS_OFF = ("在宿舍", "回宿舍", "在食堂", "食堂", "在画室", "画室", "改静物", "改画", "第三版静物", "刚吃完", "吃完饭")
CLASS_SLEEP = ("刚睡醒", "睡醒", "刚起", "刚醒", "赖床", "被窝", "窗帘", "床上", "在宿舍", "宿舍里", "窝着")


def _class_now(now):
    """现在是否正在上课：返回 (课名, 开始, 结束) 或 None。"""
    try:
        from domain import world
        table = world.classes(now)
        cur = now.hour * 60 + now.minute
        def hm(x):
            h, m = str(x).split(":"); return int(h) * 60 + int(m)
        for name, _period, start, end in table:
            if hm(start) <= cur < hm(end):
                return name, start, end
    except Exception:
        pass
    return None


def _class_fix(msgs, his: str, out: str, now_dt, provider: str, proactive: bool = False):
    """上课时间说"刚下课/在画室改静物"：按真实课表重写；无课返回 None。"""
    if os.environ.get("XIAOMAN_CLASS_GUARD", "1") in ("0", "false", "no"):
        return None
    now = now_dt or datetime.datetime.now()
    slot = _class_now(now)
    if not slot:
        t0 = out or ""
        active = ("在上课", "正在上", "上课中", "摸鱼", "课中", "课上")
        if "课" not in t0 or not any(w in t0 for w in active):
            return None
        nudge = (f"（现在是 {now:%H:%M}，今天这个时段没有课/已经下课；别写在课上或摸鱼中；"
                 "说说你此刻真实在做什么，重写刚才那句，只输出一句。）")
        again = _rewrite(msgs, out, nudge, provider)
        if again and not (("课" in again) and any(w in again for w in active)):
            return again
        return "" if proactive else "这会儿没课。"
    name, start, end = slot
    t = out or ""
    wrong = any(w in t for w in CLASS_CLAIM)
    # 地点词只在“主动消息”或“他在问上课/在哪”时算矛盾；否则“吃食堂吧”这种建议会被误伤
    class_related = proactive or any(w in (his or "") for w in ("上课", "下课", "课", "在哪", "在干嘛", "干嘛呢", "忙什么", "忙啥"))
    off = class_related and any(w in t for w in CLASS_OFF)
    sleep_claim = proactive and any(w in t for w in CLASS_SLEEP)   # 上课时段主动说刚睡醒/窗帘/室友
    if not wrong and not off and not sleep_claim:
        return None
    nudge = (f"（现在是 {now:%H:%M}，你正在上{name}（{start}–{end}），还没下课；"
             "不要写“刚下课/没课/在画室改静物/回宿舍/吃饭”。只说你此刻在课上的事；"
             "重写刚才那句，只输出一句。）")
    again = _rewrite(msgs, out, nudge, provider)
    if again and not any(w in again for w in CLASS_CLAIM) and not any(w in again for w in CLASS_OFF) and not (proactive and any(w in again for w in CLASS_SLEEP)):
        return again
    if proactive:
        return ""                                    # 主动消息改不好就这条不发，别发错的
    return f"还没下课，正在上{name}。"


TIME_NIGHT = ("半夜", "大半夜", "凌晨", "熬夜", "还没睡", "零点", "过零点", "真睡", "困得", "还不睡", "不睡")
# 单独的“早点睡/睡吧/晚安”是正常关心，不当作“现在已经是夜里”的声明（20:00 感冒了说早点睡没错）
TIME_SLEEP_ADVICE = ("早点睡", "睡吧", "晚安", "去睡", "快睡", "该睡", "该睡了", "去躺", "睡了")
TIME_HIS = ("点", "半夜", "凌晨", "晚", "早", "中午", "下午", "晚上", "睡", "醒")
TIME_DARK = ("天黑", "黑透", "天都黑", "夜色", "漆黑", "摸黑", "路灯亮", "天亮了", "天亮透", "大天亮")
# 武汉（约 30.6°N）粗近似；只用于光线守卫，不用于精确天文
SUNRISE_HOUR = {1: 7, 2: 7, 3: 6, 4: 6, 5: 5, 6: 5, 7: 5, 8: 6, 9: 6, 10: 6, 11: 7, 12: 7}
SUNSET_HOUR = {1: 17, 2: 18, 3: 18, 4: 19, 5: 19, 6: 19, 7: 19, 8: 18, 9: 18, 10: 17, 11: 17, 12: 17}


def _light_phase(out: str, hour: int, month: int | None = None) -> str:
    """返回 'dark'（白天说天黑）/ 'bright'（夜里说天亮）/ ''；过渡带保守不判。"""
    t = out or ""
    m = int(month or datetime.datetime.now().month)
    sr = SUNRISE_HOUR.get(m, 6); ss = SUNSET_HOUR.get(m, 18)
    if sr + 1 <= hour < ss - 1:
        return "dark" if any(w in t for w in ("天黑", "黑透", "天都黑", "漆黑", "摸黑", "夜色")) else ""
    if hour >= ss + 1 or hour < sr - 1:
        return "bright" if any(w in t for w in ("天亮了", "天亮透", "大天亮")) else ""
    return ""


def _light_mismatch(out: str, hour: int, month: int | None = None) -> bool:
    return bool(_light_phase(out, hour, month))


def _time_fix(msgs, his: str, out: str, now_dt, provider: str) -> str:
    """白天却把回复写成"半夜/还没睡"：隔了几小时/隔天回来时最常见的时间错位。"""
    import os
    if os.environ.get("XIAOMAN_TIME_GUARD", "1") in ("0", "false", "no"):
        return ""
    now = now_dt or datetime.datetime.now()
    hour = now.hour; month = now.month
    night_bad = 6 <= hour < 22 and any(w in (out or "") for w in TIME_NIGHT)
    phase = _light_phase(out, hour, month)
    light_bad = bool(phase)
    if not night_bad and not light_bad:
        return ""
    # 他明确在纠正时间（"已经12点了/中午/白天/不是半夜"）时，不能因为他提到"点"就放行
    _correct = any(w in (his or "") for w in ("中午", "白天", "不是半夜", "已经12点", "12点了", "现在几点"))
    if night_bad and any(w in (his or "") for w in TIME_HIS) and not _correct:
        return ""                                    # 他自己在聊时间/睡觉，别硬改
    period = ("凌晨" if hour < 5 else "早上" if hour < 11 else "中午" if hour < 14
              else "下午" if hour < 18 else "晚上")
    if light_bad:
        nudge = (f"（现在是 {now:%m-%d %H:%M}（{period}），外面{'亮着' if phase == 'dark' else '还黑着'}；"
                 f"别说“{'天黑/黑透' if phase == 'dark' else '天亮了'}”。用当前时段重写刚才那句，只输出一句。）")
    else:
        nudge = (f"（现在是 {now:%m-%d %H:%M}（{period}），不是夜里；他没在熬夜。"
                 "他刚在纠正时间，别写“零点/半夜/大半夜”；用当前时段重写刚才那句，只输出一句。）")
    again = _rewrite(msgs, out, nudge, provider)
    if again and not any(w in again for w in TIME_NIGHT):
        if not (light_bad and _light_mismatch(again, hour, month)):
            return again
    # 确定性回落：每一条都按真实方向说，不硬编“晚上/早上”
    if light_bad:
        if phase == "dark":
            return "啊，都这个点了。我记岔了，外面还亮着。"
        return "啊，还没亮呢。我看错时间了，外面还黑着。"
    if _correct:
        return f"啊，都{period}了。我刚睡迷糊了，还以为是晚上。"
    if night_bad:
        return f"啊，都{period}了，不是夜里。"
    return again


def _question_fix(msgs, his: str, out: str, provider: str) -> str:
    """连发/盘问感：一句里两个以上问号，改成最多一个（其余陈述或删）。"""
    import os
    if os.environ.get("XIAOMAN_QUESTION_GUARD", "1") in ("0", "false", "no"):
        return ""
    if (out or "").count("？") + (out or "").count("?") < 2:
        return ""
    nudge = "（最多留一个问号，其余改成陈述或删掉；不要连续追问。只输出改好的一句。）"
    return _rewrite(msgs, out, nudge, provider)


ACK_AGREE = {"确实", "是啊", "对", "对的", "可不是", "我也是", "你说得对", "那挺好",
             "听起来不错", "行吧", "可以", "好呀", "挺好"}


CLARIFY_ASK = ("啥意思", "什么意思", "没懂", "没听明白", "看不懂", "摸不着头脑", "怎么突然", "为什么突然",
               "说啥", "啥啊", "啥？", "啥?", "什么鬼", "怎么回事", "怎么说起", "为什么说这个", "突然说", "没头没脑")
ODD_ASK = ("有点怪", "好怪", "奇怪", "不对劲")


ANSWER_ASK = ("你觉得我", "你讨厌", "你喜欢", "你最", "你怎么看", "你对我", "你印象", "你是什么样", "你喜不喜欢", "你介意")
ANSWER_PAD = ("啊？", "啊?", "啊，", "啊,", "嗯，", "嗯?", "嗯？", "怎么突然问这个", "突然问这个", "我想想", "让我想想", "这个问题", "怎么说呢", "呃，", "呃，")


def _answer_first_fix(msgs, his: str, out: str, provider: str) -> str:
    """他问看法/喜好/印象：先给判断，不要“啊？怎么突然问这个/我想想”的铺垫或只反问。"""
    import os
    if os.environ.get("XIAOMAN_ANSWER_FIRST", "1") in ("0", "false", "no"):
        return ""
    h = (his or "").strip()
    t = (out or "").strip()
    if not any(w in h for w in ANSWER_ASK):
        return ""
    head = t[:14]
    pad = any(t.startswith(w) for w in ANSWER_PAD) or any(w in head for w in ("怎么突然问这个", "突然问这个", "我想想", "让我想想"))
    only_question = (t.endswith(("？", "?")) and len(t) <= 14)
    if not pad and not only_question:
        return ""
    nudge = ("（他在问你对他的看法/你的喜好/印象，不是问“为什么突然问”。第一句先给一个具体判断或答案，"
             "可以带一点自嘲或具体事；再接一句。不要用“啊/怎么突然问这个/我想想/这个问题”开头，不要整句只反问。"
             "只输出一句或两句，40 字内。）")
    again = _rewrite(msgs, out, nudge, provider)
    if again and not any(again.strip().startswith(w) for w in ANSWER_PAD) and not (again.strip().endswith(("？", "?")) and len(again.strip()) <= 14):
        return again
    return ""


TIME_FEEDBACK = ("画糊涂", "记岔", "记错", "时间错", "搞错", "看错时间", "记混", "睡糊涂", "时间记")


def _clarify_fix(msgs, his: str, out: str, provider: str) -> str:
    """他听不懂上一句/问为什么突然说这个：先补背景；说时间记岔了就先认这个。"""
    import os
    if os.environ.get("XIAOMAN_CLARIFY_GUARD", "1") in ("0", "false", "no"):
        return ""
    h = (his or "").strip()
    if any(w in h for w in TIME_FEEDBACK):
        nudge = ("（他是在说你时间记岔了/画糊涂了，不是嫌你没看手机。先认这个：哪句时间说错了，补一句正确的时间/安排；"
                 "别解释“没看手机/画进去了”，别反问他。只输出一句，20 字内。）")
        return _rewrite(msgs, out, nudge, provider)
    if any(w in h for w in ODD_ASK):
        nudge = ("（他是在说刚才那句/图有点怪，不是说他自己的情绪。先问一句哪儿怪，或补一句你刚才的意思；"
                 "别直接说“我也没缓过来/是有点怪”。只输出一句，20 字内。）")
        return _rewrite(msgs, out, nudge, provider)
    if not any(w in h for w in CLARIFY_ASK):
        return ""
    last = next((m.get("content") or "" for m in reversed(msgs) if m.get("role") == "assistant"), "")
    if not last:
        return ""
    nudge = ("（他这句是在问上一句什么意思/为什么突然说这个。先用一句补背景——昨晚的梦/上次的事/你刚才在干嘛，"
             "再正常接；别反问他“哪句岔了”，别换话题，别端着。只输出一句。）")
    return _rewrite(msgs, out, nudge, provider)


def _nag_fix(msgs, his: str, out: str, provider: str) -> str:
    """他嫌她管太多/老妈子：退半步，不继续叮嘱、不辩解。"""
    import os
    if os.environ.get("XIAOMAN_NAG_GUARD", "1") in ("0", "false", "no"):
        return ""
    from domain import cooling
    if not cooling.is_pushback(his):
        return ""
    t = out or ""
    if not (any(w in t for w in cooling.CARE) or any(w in t for w in cooling.DEFEND)):
        return ""
    nudge = ("（他刚嫌你管太多/像老妈子/让你别管。别继续关心吃饭睡觉，别解释“我担心你/为你好”，别反问他；"
             "退半步、短句、平等；可以自嘲一句，但别继续念。重写刚才那句，只输出一句，20 字内。）")
    again = _rewrite(msgs, out, nudge, provider)
    if again and not (any(w in again for w in cooling.CARE) or any(w in again for w in cooling.DEFEND)):
        return again
    return "行，我不念了。"


WAKE_RE = None
CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}


def _wake_hour(text: str):
    """从“我九点多起的/睡到十点”里取整点；没有返回 None。"""
    import re
    m = re.search(r"(?:我|自己)?\s*(十[一二]?|[一二两三四五六七八九]|\d{1,2})\s*点多?\s*(?:才|就)?\s*起", text or "")
    if not m:
        return None
    raw = m.group(1)
    try:
        return int(raw)
    except ValueError:
        return CN_NUM.get(raw)


AWOKE_WORDS = ("刚睡醒", "刚起", "刚醒", "才醒", "还没起", "刚爬起来", "刚睡起来")
OWN_IT_CALL = ("你不是", "你刚说", "你刚才说", "刚才说", "之前说", "前面说", "怎么又", "前后", "不是说")


def _first_activity_today(session_id: str, now: datetime.datetime):
    """今天她（assistant）最早一条消息的时间/内容；只读 DB。给她“别把已经做过的事说成刚起”用。"""
    try:
        import sqlite3
        from domain import memory as _m
        conn = sqlite3.connect(str(_m.DB), timeout=3)
        try:
            start = datetime.datetime.combine(now.date(), datetime.time.min).timestamp()
            row = conn.execute(
                "SELECT at,content FROM messages WHERE session_id=? AND role='assistant' AND at>=? AND at<? ORDER BY at LIMIT 1",
                (session_id, start, now.timestamp())).fetchone()
        finally:
            conn.close()
        return (float(row[0]), str(row[1] or "")) if row else None
    except Exception:
        return None


def _awake_fix(msgs, his: str, out: str, session_id: str, now_dt, provider: str) -> str:
    """她已经发过消息/起来过，别过一会儿又说“刚睡醒/刚起”。"""
    import os
    if os.environ.get("XIAOMAN_AWAKE_GUARD", "1") in ("0", "false", "no"):
        return ""
    if not any(w in (out or "") for w in AWOKE_WORDS):
        return ""
    now = now_dt or datetime.datetime.now()
    first = _first_activity_today(session_id, now) if session_id else None
    if not first:
        return ""
    at, txt = first
    gap = (now.timestamp() - at) / 60.0
    if gap < 15:
        return ""
    hm = datetime.datetime.fromtimestamp(at).strftime("%H:%M")
    nudge = (f"（你 {hm} 已经发过消息/起来收拾过（“{txt[:18]}”）；现在 {now:%H:%M}，别说“刚睡醒/刚起/刚醒”；"
             "按实际说“醒了一会儿了/早醒了，脑子还糊着”之类；只输出一句。）")
    again = _rewrite(msgs, out, nudge, provider)
    if again and not any(w in again for w in AWOKE_WORDS):
        return again
    if "周六" in (his or ""):
        return "哦对，周六。醒了一会儿了，脑子还糊着"
    return "醒了一会儿了，脑子还糊着。"


def _own_it_fix(msgs, his: str, out: str, session_id: str, now_dt, provider: str) -> str:
    """他抓到她前后对不上（“你不是9:44就起来了吗”）：别解释“那会儿…”，先认/说岔了。"""
    import os
    if os.environ.get("XIAOMAN_OWN_IT_GUARD", "1") in ("0", "false", "no"):
        return ""
    h = his or ""
    call_out = any(w in h for w in OWN_IT_CALL)
    blame = "乱解释" in h and any(w in (out or "") for w in ("没解释", "真没转过来", "就是没", "那会儿"))
    if not call_out and not blame:
        return ""
    if not call_out and not any(w in h for w in ("睡醒", "刚起", "刚醒", "起来", "收完", "九点", "9:44", "9：44")):
        # 他说“乱解释”：只要今天有更早活动、且她在解释“没解释/那会儿”，就认
        if not (blame and _first_activity_today(session_id, now_dt or datetime.datetime.now())):
            return ""
    if not any(w in (out or "") for w in ("那会儿", "刚才", "清桌面", "脑子没醒", "刚睡醒", "刚起", "刚醒", "人醒了")):
        return ""
    if (out or "").lstrip().startswith(("对", "是", "我错", "我说岔", "嗯，对", "嗯对")):
        return ""
    now = now_dt or datetime.datetime.now()
    first = _first_activity_today(session_id, now) if session_id else None
    hm = datetime.datetime.fromtimestamp(first[0]).strftime("%H:%M") if first else ""
    nudge = (f"（他抓到你前后对不上：你 {hm or '早先'} 已经发过消息/起来过。别解释“那会儿…”，先认："
             "对，我早就起了/刚说“刚睡醒”说岔了，脑子还糊着。只输出一句。）")
    again = _rewrite(msgs, out, nudge, provider)
    if again and any(w in again for w in ("对", "是", "我说岔", "说错", "记岔", "刚说")):
        return again
    if hm:
        return f"对，我{hm}就起了，刚说“刚睡醒”说岔了，脑子还糊着。"
    return "对，是我说岔了，脑子还糊着。"


def _wake_fix(msgs, his: str, out: str, now_dt, provider: str) -> str:
    """7:40 说“我九点多起的”：还没到点，别把未来起床说成已经发生。"""
    import os
    if os.environ.get("XIAOMAN_WAKE_GUARD", "1") in ("0", "false", "no"):
        return ""
    now = now_dt or datetime.datetime.now()
    h = _wake_hour(out)
    if h is None or h <= now.hour or now.hour >= 12:
        return ""
    nudge = (f"（现在才 {now:%H:%M}，还没到 {h} 点；别把“{h} 点多才起”说成已经发生。"
             "说你现在刚起/正收拾去上课；重写刚才那句，只输出一句。）")
    again = _rewrite(msgs, out, nudge, provider)
    if again and (_wake_hour(again) is None or (_wake_hour(again) or 0) <= now.hour):
        return again
    return "早啊。我刚起，正收拾去上课。" if (his or "").strip().rstrip("。.!！~～") == "早" else "刚起，正收拾呢。"


FOOD_CARE = ("吃", "饿", "早饭", "午饭", "晚饭", "空着肚子", "好好吃", "配的牛奶")


def _repeat_care_fix(msgs, his: str, out: str, provider: str) -> str:
    """同一件关心别连着问：他刚答过吃没吃，她还在追问“空着肚子/真就”。"""
    import os
    if os.environ.get("XIAOMAN_REPEAT_CARE", "1") in ("0", "false", "no"):
        return ""
    t = out or ""
    if not any(w in t for w in FOOD_CARE):
        return ""
    last = next((m.get("content") or "" for m in reversed(msgs or []) if m.get("role") == "assistant"), "")
    if not last or not any(w in last for w in FOOD_CARE):
        return ""
    nudge = ("（吃饭这事刚问过/他刚答过；别再追问“空着肚子/真就/吃没吃”；先把他的问题答完，或接他的课/换话题；"
             "只输出一句，20 字内。）")
    again = _rewrite(msgs, out, nudge, provider)
    if again and not any(w in again for w in ("空着肚子", "真就", "吃没吃", "吃了吗", "吃了没")):
        return again
    return ""                       # 不编“吃了/没吃”；改写失败保留原句，由 prompt 兜底


def _backchannel_fix(msgs, his: str, out: str, provider: str) -> str:
    """他只是应一声/同意：别另起话题、别编他的事、别追问。"""
    import os
    if os.environ.get("XIAOMAN_BACKCHANNEL_GUARD", "1") in ("0", "false", "no"):
        return ""
    h = (his or "").strip().rstrip("。.!！~～")
    if h not in ACK_AGREE:
        return ""
    last = next((m.get("content") or "" for m in reversed(msgs) if m.get("role") == "assistant"), "")
    if not last:
        return ""
    nudge = ("他只应了一声/同意，不是让你解释或另起话题。顺着刚才那件事接一句短反应，"
             "别替他补事实，别突然转去睡/劝；别问新问题。只输出一句，不超过 15 字。")
    return _rewrite(msgs, out, nudge, provider)


def _continuation_fix(msgs, his: str, out: str, provider: str) -> str:
    """他只是在接话/应一声：别先解释或复述你上一句。"""
    import os
    if os.environ.get("XIAOMAN_CONTINUATION_GUARD", "1") in ("0", "false", "no"):
        return ""
    h = (his or "").strip()
    if not h or len(h) > 12 or "？" in h or "?" in h:
        return ""
    if any(w in h for w in ("看看", "看这个", "看下", "这张", "图里", "图呢")):
        return ""                              # “看看这个/图”不是接话，别把上一句梦/话题硬续上
    if h in ("嗯", "哦", "啊", "好", "行", "OK", "ok", "嗯嗯", "哦哦", "好嘞", "好吧", "收到", "知道了"):
        return ""
    if not (len(h) <= 6 or h.startswith(("我说", "不是", "已经", "这么", "你", "那", "这"))):
        return ""
    last = next((m.get("content") or "" for m in reversed(msgs) if m.get("role") == "assistant"), "")
    if not last:
        return ""
    head = (out or "").strip()[:12]
    if not (head.startswith(("哦", "嗯", "啊", "对", "是")) or "我" in head):
        return ""
    nudge = ("他是在接你的话/应你一声，不是让你解释或复述你上一句。别先来一句自己的说明；"
             "直接接住他的意思，或往下走一步。只输出一句。")
    return _rewrite(msgs, out, nudge, provider)


def _fabrication_guard(msgs, his: str, out: str, facts: list, context: str, provider: str) -> dict:
    """直出路径只加一道"别编他没说过的事"的检查：命中先带草稿重写，仍可疑就退回安全短句。"""
    import os
    if os.environ.get("XIAOMAN_FAB_GUARD", "1") in ("0", "false", "no"):
        return {}
    try:
        from domain import humanity
        res = humanity.fabrication(out, his, facts=facts, context=context, provider="deepseek-flash")
    except Exception as exc:
        return {"failed": True, "note": type(exc).__name__}
    if res.get("failed") or res.get("clean") is not False:
        return {}
    nudge = "别引用他没说过的事（具体时间/地方/往事）；只接他刚说的，或说你自己。"
    again = _rewrite(msgs, out, nudge, provider)
    if not again:
        return {"clean": False, "suspect": res.get("suspect"), "blocked": True}
    try:
        chk = humanity.fabrication(again, his, facts=facts, context=context, provider="deepseek-flash")
    except Exception:
        chk = {"clean": True}
    if chk.get("failed") or chk.get("clean") is not False:
        return {"clean": False, "suspect": res.get("suspect"), "rewritten": True, "text": again}
    return {"clean": False, "suspect": res.get("suspect"), "blocked": True}


def _need_comfort(his: str, out: str) -> bool:
    if not _his_feeling(his):
        return False
    return not any(w in (out or "") for w in COMFORT_REPLY)


DAY_WORDS = prompt_mod.DAY_WORDS   # 与提示词注入 day_plan 的门控共用一份，避免两套口径漂移
GENERIC_REPLY = ("上课", "画画", "就那样", "还行", "没干嘛", "改图", "画了点")


def _day_plan(state: dict) -> str:
    if str(state.get("day_plan_day") or "") != datetime.date.today().isoformat():
        return ""
    try:
        d = json.loads(state.get("day_plan") or "{}")
    except Exception:
        return ""
    parts = [str(d.get(k) or "").strip() for k in ("morning", "afternoon", "evening", "note")]
    return "；".join(x for x in parts if x)


def _plan_fix(msgs, his: str, out: str, state: dict, provider: str) -> str:
    """他问今天/在干嘛，回复却只有"上课/画画"这种空话时，用今天的具体经历重生成。"""
    if not any(w in (his or "") for w in DAY_WORDS):
        return ""
    plan = _day_plan(state)
    if not plan:
        return ""
    segs = [x.strip() for x in re.split(r"[，。；、,;]", plan) if len(x.strip()) >= 3]
    r = out or ""
    used = any(seg in r or r in seg for seg in segs)
    generic = any(w in r for w in GENERIC_REPLY) or len(r) <= 6
    if used or not generic:
        return ""
    nudge = ("（你今天的经历：" + plan[:120] + "。重写这句：从里面挑一件具体的事说，"
             "别只回“上课/画画/还行”。只输出改好的那句。）")
    return _rewrite(msgs, r, nudge, provider)


IMAGE_MISS_WORDS = ("没显示", "看不到", "看不见", "没收到图", "没看到图", "是什么图")
PAINT_WORDS = decision_mod.PAINT_WORDS   # 与 plan() 的"别把话拐回画"共用一份词表
ASSUME_WORDS = ("你不开心", "你生气", "你被骂", "谁惹你", "你委屈", "你难过", "你在生", "你烦",
                "你难受", "怎么不开心", "你心情", "惹你了")


def _assume_fix(msgs, his: str, out: str, provider: str) -> str:
    """他没说自己不开心，别替他补情绪；补了就重写。"""
    import os
    if os.environ.get("XIAOMAN_ASSUME_GUARD", "1") in ("0", "false", "no"):
        return ""
    if not any(w in (out or "") for w in ASSUME_WORDS):
        return ""
    if _his_feeling(his):
        return ""
    nudge = ("（他没说自己不开心、也没说被谁惹。别替他编情绪；把话收回来，接他的话或说你自己。"
             "只输出改好的一句。）")
    return _rewrite(msgs, out, nudge, provider)


def _topic_fix(msgs, his: str, out: str, provider: str) -> str:
    """他这句没提画、她却把话拐到画上：换别的细节重写一句，别每轮都聊画。"""
    import os
    if os.environ.get("XIAOMAN_TOPIC_GUARD", "1") in ("0", "false", "no"):
        return ""
    t = his or ""
    if not any(w in (out or "") for w in PAINT_WORDS):
        return ""
    if any(w in t for w in PAINT_WORDS):
        return ""
    nudge = ("（他这句没提画。把上面那句重写：不要拐到画画，换成别的日常（课/吃的/室友/猫/手机/钱）"
             "或直接接他的话；只输出改好的一句。）")
    return _rewrite(msgs, out, nudge, provider)


def _image_fix(msgs, vision_desc: str, out: str, provider: str) -> str:
    """识图成功但她却说"图没显示"：用识图结果重生成，别让偶发错误发出去。"""
    if not vision_desc or not any(w in (out or "") for w in IMAGE_MISS_WORDS):
        return ""
    nudge = ("（识图结果：" + vision_desc[:200] + "。你已经看到图了，重写一句：直接接图里的意思或情绪，"
             "不要说没显示/看不到。只输出改好的那句。）")
    return _rewrite(msgs, out, nudge, provider)


def _comfort_fix(msgs, his: str, out: str, provider: str, session_id: str = "", now_dt=None) -> str:
    """他难受时的安抚补丁。但如果她自己今天也崩/没电，不逼她硬撑；允许她说接不住/晚点。"""
    can_break = False
    if session_id:
        try:
            from domain import emotion as _em
            em = _em.compute(session_id, now_dt or datetime.datetime.now())
            can_break = bool(em.get("can_breakdown"))
        except Exception:
            can_break = False
    if can_break:
        if not _need_comfort(his, out) and not any(w in (out or "") for w in ("我在", "别", "先别", "听着")):
            return ""
        nudge = ("（你自己今天也崩/没电，他却在难受。别硬撑安慰、也别追问；先照顾自己：可以说“我现在接不住，晚点听你说”，"
                 "或“让我缓会儿，晚点我找你”；如果还是想接，只接一句短的。只输出一句。）")
        return _rewrite(msgs, out, nudge, provider)
    if not _need_comfort(his, out):
        return ""
    return _rewrite(msgs, out, COMFORT_NUDGE, provider)


HALF_STEP_NUDGE = ("（你刚才只回答了他，话头没往下递。重写这一句：先答完，"
                   "再补一句你的反应、你自己的一件事，或一个真问题。只输出改好的那句。）")

_SELF_WORDS = ("我", "咱", "咋", "啥")   # 有"我"或反问词，才算把话头递出去了


def _dead_end(out: str, his: str, dec_plan: dict | None = None) -> bool:
    """direct 直出后判一下：是不是"答完就关门"。"""
    r = (out or "").strip()
    if not r or len(r) > 8 or r in _SAFE_REPLY_SET:
        return False
    # plan() 这轮已经告诉她"你也短、别追问"，这里就不能再逼她补一个问题——同轮对冲。
    # 他说"好累"时旧行为是：提示词说别追问 → 她回"在呢，你说" → 这里判死 → 逼她追问。
    if dec_plan and dec_plan.get("short"):
        return False
    if re.search(r"[？?]|(吗|呢|吧|么)$", r):
        return False
    if any(k in r for k in _SELF_WORDS):
        return False
    return True


def _half_step(msgs, out: str, his: str, provider: str, dec_plan: dict | None = None) -> dict:
    """死胡同回复：让它带着"再补一句"重生成一次；失败就保留原句。"""
    if not _dead_end(out, his, dec_plan):
        return {"hit": False, "regenerated": False, "text": ""}
    again = _rewrite(msgs, out, HALF_STEP_NUDGE, provider)
    if again and again != (out or "").strip():
        return {"hit": True, "regenerated": True, "text": again}
    return {"hit": True, "regenerated": False, "text": ""}


INITIATIVE_NOTE = (
    "\n[主动]\n"
    "- 这是你自己起的话头，不是回他上一句；想带旧事/梦可以，但要说清是什么时候、别让他摸不着头脑。\n"
    "- 不要解释“为什么没回/手机震才看见/回晚了/刚看见你”；你是主动起话头，不是补回消息。\n"
    "- 说你此刻自己的一件事（在做什么、看到什么、突然想到什么）或你的情绪/想法（烦、高兴、突然想通），一句话，不超过 25 字；不用每次只报备在干嘛。\n"
    "- 不要把昨晚的梦/旧事说成今天刚发生的（梦见吃的不等于刚吃完）；现在的事按 day_plan/此刻写。\n"
    "- 可以带昨晚的梦/旧事，但要说清“昨晚梦见…”；别把梦里的感觉说成现在，也别只说半句让人摸不着头脑。\n"
    "- 用陈述句，不提问；不问候、不提\"看你没说话\"这类元信息；他不一定马上回，发完就放下。\n"
    "- 主题不要天天都是画室/静物/改画/画画；如果最近主动消息已经说过画，这次必须换别的（吃的/猫/室友/家里/钱/二手/剧/课/朋友/看到的事/想法/情绪）。\n"
    "- 下面最后一条 user 是系统给你的任务说明，不是他说的话；不要回应它、不要复述它。\n"
)


GUILT_WORDS = ("几天没", "两天没", "一天没", "好久没", "多久没", "没回我", "不回我",
               "是不是不想理", "不想理我", "你不在", "等你", "还知道回来", "把我忘了", "忘了我吧",
               "你消失了", "怎么不理人", "不理人", "你都不来", "把我删了", "删了我", "拉黑")


PROACTIVE_BAD = ("才看见你", "刚看见你", "刚看到你", "才看到你", "手机震", "没看手机", "回你消息慢",
                 "回晚了", "刚回你", "才回你")


def _proactive_ok(text: str) -> bool:
    """主动消息硬规则：不得提他的缺席/未回复/愧疚；也不许解释“刚看见你/手机震/回晚了”。"""
    t = text or ""
    return not any(w in t for w in GUILT_WORDS) and not any(w in t for w in PROACTIVE_BAD)


def initiative_text(session_id: str = "default", provider: str | None = None, now_dt=None) -> str:
    """主动开口的那一句。不写消息、不推进关系，只生成 + 过出站闸门。

    生成失败、被闸门拦、或者空字符串，都返回 ""；调用方看到空就不发。
    """
    provider = provider or default_provider()
    _expire_her_action(session_id, now_dt)
    try:
        from domain import topics as _topics
        plan = _topics.dayplan_from_state(get_state(session_id))
        recent = memory.recent_proactive(session_id, 5)
        recent_texts = [x.get("content", "") for x in recent]
        variety = _topics.proactive_variety(recent_texts, plan, now=now_dt)
    except Exception:
        _topics = None
        plan = {}
        recent_texts = []
        variety = ""
    try:
        msgs, _ = build("", session_id=session_id, now_dt=now_dt,
                        history=[], mode="daily", provider=provider, proactive=True)
        msgs[0]["content"] = msgs[0]["content"] + INITIATIVE_NOTE + variety
        msgs[-1] = {"role": "user", "content": "（系统任务：主动给他发一条。这条不是他说的，别回应它。）"}
        import datetime as _dt
        _now = now_dt or _dt.datetime.now()

        def _bad(t):
            if _topics is None:
                return []
            return _topics.proactive_repeat_terms(recent_texts, t) + _topics.future_plan_terms(plan, _now, draft=t)
        draft = llm_chat(msgs, provider=provider, max_tokens=60, temperature=1.0)
    except Exception:
        return ""
    text = (shape_info(sanitize(draft))[0] or "").strip().split("\n")[0].strip()
    if not text:
        return ""
    if len(text) > 40:
        cut = min([i for i in (text.find(x) for x in "。！？…") if i > 0] or [40])
        text = text[:cut + 1].strip()
    # 防重复/防提前：和今天已主动说过的事/还没发生的时段撞了 → 改写一次；还撞就不发
    bad = _bad(text)
    if bad:
        nudge = ("（你刚才那条和今天已经主动说过的事/还没发生的时段撞了：" + "、".join(dict.fromkeys(bad))[:20] +
                 "。换成今天**已经发生、且之前没说过**的一件小事；只输出一句陈述句，不提问、不报备；没有就写一句真的想法/情绪。）")
        again = _rewrite(msgs, text, nudge, provider)
        cand = ""
        if again:
            cand = (shape_info(sanitize(again))[0] or "").strip().split("\n")[0].strip()
            if len(cand) > 40:
                cut = min([i for i in (cand.find(x) for x in "。！？…") if i > 0] or [40])
                cand = cand[:cut + 1].strip()
        if not cand or _bad(cand):
            return ""
        text = cand
    classed = _class_fix([], "", text, now_dt, provider, proactive=True)
    if classed is not None:
        if not classed:
            return ""
        text = classed
    out, gate = _gate(text, "daily", "", f"initiative:{session_id}")
    if gate.get("blocked") or not _proactive_ok(out):
        return ""
    try:
        from domain import cooling
        if cooling.active(session_id) and any(w in out for w in cooling.CARE):
            return ""
    except Exception:
        pass
    # 主动消息主题轮换：最近说过画、这次又是画 → 重写一次；改不过来就不发（宁可少一条，别再天天画）
    if _topics is not None and _topics.proactive_needs_nonpaint(recent_texts, out):
        again = _rewrite(msgs, out, _topics.paint_switch_nudge(recent_texts, plan), provider)
        cand = ""
        if again:
            cand = (shape_info(sanitize(again))[0] or "").strip().split("\n")[0].strip()
            if len(cand) > 40:
                cut = min([i for i in (cand.find(x) for x in "。！？…") if i > 0] or [40])
                cand = cand[:cut + 1].strip()
        if not cand or _topics.is_paint(cand):
            return ""
        out2, gate2 = _gate(cand, "daily", "", f"initiative:{session_id}")
        if gate2.get("blocked") or not _proactive_ok(out2) or _topics.is_paint(out2):
            return ""
        out = out2
    if _bad(out):
        return ""
    try:
        _record_her_action(out, session_id)
    except Exception:
        pass
    return out


def _relation_snapshot(session_id: str) -> dict:
    s = get_state(session_id)
    return {"stage": int(float(s.get("relationship_stage", 0) or 0)),
            "familiarity": float(s.get("familiarity", 0) or 0),
            "trust": float(s.get("trust", 0) or 0),
            "boundary": float(s.get("boundary", 1) or 1),
            "incident_penalty": float(s.get("incident_penalty", 0) or 0),
            "manual": s.get("stage_mode") in ("simulated", "manual"),
            "duplicate": True}


def _write_trace(rec: dict):
    try:
        path = _trace_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as exc:
        rec["trace_error"] = type(exc).__name__


def _cases_dir() -> Path:
    return Path(os.environ.get("XIAOMAN_CASES_DIR") or (D / "logs" / "cases"))


def _write_case(rec: dict, raw: str = ""):
    """把"被审稿/闸门插过手"的轮次落盘：原稿和终稿都留，方便以后回看和训判官。"""
    review = rec.get("review") or {}
    gate = review.get("gate") or {}
    issues = review.get("issues") or []
    half = rec.get("half_step") or {}
    trigger = bool(issues) or bool(gate.get("blocked")) or bool(rec.get("review_fallback")) \
        or bool(rec.get("truncated")) or bool(rec.get("model_error")) or bool(rec.get("recheck_failed")) \
        or bool(half.get("hit"))
    if not trigger:
        return
    try:
        d = _cases_dir()
        d.mkdir(parents=True, exist_ok=True)
        day = time.strftime("%Y-%m-%d", time.localtime(rec.get("at") or time.time()))
        item = {"at": rec.get("at"), "session_id": rec.get("session_id"),
                "request_id": rec.get("request_id"), "his": rec.get("his"),
                "raw": raw, "out": rec.get("reply"), "mode": rec.get("mode"),
                "model": rec.get("model"), "issues": issues,
                "rewrite": bool(rec.get("rewrite_adopted")),
                "fallback": bool(rec.get("review_fallback")),
                "gate": {"blocked": bool(gate.get("blocked")), "safety": gate.get("safety") or "",
                         "guard": gate.get("guard") or []},
                "truncated": bool(rec.get("truncated")), "model_error": rec.get("model_error") or ""}
        with (d / f"{day}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _sleep_reply(his: str, session_id: str, request_id: str, m: str, provider: str,
                 history_source: str, cur_stage, profile, trace: bool) -> dict:
    """quiet 模式：她睡着了不回；把他的消息记下来，早上 07:30 回访。"""
    now = datetime.datetime.now()
    wake = sleep_mod.wake_at(now)
    if request_id:
        memory.add_message(session_id, "user", his, request_id=request_id)
    else:
        memory.add_message(session_id, "user", his)
    tid = ""
    if flags.care_enabled():
        tid = add_task(session_id, "care", wake.timestamp(), {"quote": his[:60], "sleep": True})
    rec = _base_rec(session_id, request_id, his, "", m, provider, provider, cur_stage, profile, history_source)
    rec.update({"silent": True,
                "sleep": {"mode": "quiet", "wake": wake.isoformat(timespec="minutes")},
                "review": {"pass": True, "issues": [], "failed": False, "reviewed": False, "skipped": "sleep"},
                "memory_write": {"written": False, "reason": "sleep"},
                "event_write": {"written": False, "reason": "sleep"},
                "care_task": ({"id": tid, "due": wake.isoformat(timespec="minutes")}
                              if tid else {"skipped": "care_disabled"})})
    if trace:
        _write_trace(rec)
    memory.complete_turn(session_id, request_id, rec)
    return rec


def _base_rec(session_id: str, request_id: str, his: str, out: str, m: str, provider: str,
              used_provider: str, cur_stage, profile, history_source: str, now_dt=None) -> dict:
    return {"at": time.time(), "session_id": session_id, "request_id": request_id or None,
            "his": his, "reply": out, "facts": [], "stage": stage_now(now_dt.date() if now_dt else None),
            "mode": m,
            "model": used_provider, "requested_model": provider, "history_source": history_source,
            "relation": {"stage": cur_stage, "profile": profile, "safety": True},
            "review": {"pass": True, "issues": [], "failed": False, "reviewed": False},
            "recheck_failed": False, "review_fallback": False, "tools": [],
            "memory_write": {"written": False, "reason": m}, "care_task": {"skipped": m},
            "event_write": {"written": False, "reason": m},
            "messages": len(recent_messages(session_id, 50)), "guard": guard_issues(out),
            "chars": len(out), "reply_chars": len(out), "prompt_chars": 0, "truncated": False}


def _remember_event(his: str, out: str, session_id: str, request_id: str, dec_plan: dict | None = None,
                    model_error: str = "", gate: dict | None = None, fallback: bool = False,
                    now_dt=None) -> dict:
    """把这一轮有信息量的对话事件写进 events（评价/需要/立场/影响/披露）。

    规则启发式、不调模型；写失败静默、不影响回复；安全/错误/兜底路径不写；
    同一 request_id 由 event_memory 里的 claim_effect 保证只写一次；旧接口照常读。
    """
    if model_error or (gate or {}).get("blocked") or fallback:
        return {"written": False, "reason": "error_path"}
    try:
        from domain import event_memory
        return event_memory.record(his, out, session_id=session_id, request_id=request_id,
                                   decision=dec_plan, now=now_dt)
    except Exception as exc:
        return {"written": False, "reason": "error", "error": type(exc).__name__}


def _cooling_pre(his: str, session_id: str) -> None:
    try:
        from domain import cooling
        if cooling.is_pushback(his):
            cooling.start(session_id, time.time(), his[:30])
        elif cooling.is_repair(his):
            cooling.clear(session_id)
    except Exception:
        pass


def reply(his: str, history=None, provider=None, plain=False,
          profile=None, subtle=False, now_dt=None, trace=True, session_id="default",
          request_id: str = "", direct: bool = False, image: str | None = None, image_hint: str | None = None,
          expression_mode: str = "", deep_stance: str = "") -> dict:
    """profile：只影响本轮的提示词，不写库、不推进关系；不传则按库里的真实状态。"""
    provider = provider or default_provider()
    request_id = (request_id or "").strip()
    llm_context(session_id, request_id)
    started, cached = memory.acquire_turn(session_id, request_id, his)
    if cached is not None:
        cached["duplicate"] = True
        return cached
    if started != "start":
        raise DuplicateTurn(request_id)
    _reset_rewrite_failures()
    _cooling_pre(his, session_id)
    try:
        rec = _reply(his, history=history, provider=provider, plain=plain, profile=profile,
                     subtle=subtle, now_dt=now_dt, trace=trace, session_id=session_id,
                     request_id=request_id, direct=direct, image=image, image_hint=image_hint,
                     expression_mode=expression_mode, deep_stance=deep_stance)
        fails = _take_rewrite_failures()
        rec["rewrite_failures"] = fails
        if isinstance(rec.get("half_step"), dict):
            rec["half_step"]["rewrite_failures"] = fails
        else:
            rec["half_step"] = {"rewrite_failures": fails}
    except Exception as exc:
        memory.fail_turn(session_id, request_id, type(exc).__name__)
        raise
    try:
        memory.maybe_close_threads(his, session_id)
    except Exception:
        pass
    if not profile:
        try:
            _record_her_action(rec.get("reply") or "", session_id)
            memory.set_state("her_story_now", "", session_id=session_id)
        except Exception:
            pass
    try:
        from domain import stance as stance_mod
        stance_mod.record(session_id, his, rec.get("reply") or "")
    except Exception:
        pass
    try:
        from domain import initiative as initiative_mod
        if any(w in (his or "") for w in initiative_mod.GOODNIGHT) or any(
                w in (rec.get("reply") or "") for w in ("晚安", "去睡", "先睡", "睡了")):
            memory.set_state("bedtime_suppressed_day", datetime.date.today().isoformat(), session_id=session_id)
            initiative_mod.cancel_bedtime(session_id)
    except Exception:
        pass
    try:
        from application import chat_shadow as _shadow
        _shadow.maybe_schedule(his=his, actual=rec.get("reply") or "", session_id=session_id, provider=provider,
                               now_dt=now_dt, request_id=request_id, mode=rec.get("mode") or "",
                               guard=rec.get("guard") or [], profile=profile, image=image)
    except Exception:
        pass
    return rec


def _budget_ok(deadline: float) -> bool:
    import os
    return time.time() < deadline or os.environ.get("XIAOMAN_TURN_BUDGET", "1") in ("0", "false", "no")


_EXPR_SENSITIVE = ("钱", "家里", "家人", "父母", "前任", "分手", "死", "未来", "毕业",
                   "工作", "房租", "穷", "富", "喜欢的人", "孤独")

# 她自己的"正在做的事"：用于跨轮连续性（别 12:59 去打饭、16:23 说刚吃完）
_HER_ACTIONS = (
    ("eat", "吃饭", 60, ("去打饭", "去打份", "去吃饭", "吃饭去", "打饭去", "去食堂")),
    ("shower", "洗澡", 40, ("去洗澡", "洗个澡", "去洗个澡")),
    ("class", "上课", 120, ("去上课", "上课去", "进教室", "去教室")),
    ("studio", "画室", 180, ("去画室", "回画室")),
    ("dorm", "回宿舍", 30, ("回宿舍", "回寝室", "回去收拾")),
    ("sleep", "睡觉", 480, ("去睡", "先睡", "睡了", "去躺")),
)
_HER_DONE = ("吃完", "吃好", "回来了", "洗完", "下课", "到了", "收工", "躺下了", "睡着了")


def _record_her_action(text: str, session_id: str):
    """从她刚说的话里抽取"要去做什么"，存一条时间线；完成词就清掉。"""
    t = text or ""
    try:
        if any(w in t for w in _HER_DONE):
            memory.set_state("her_action", "", session_id=session_id)
        for kind, label, ttl, words in _HER_ACTIONS:
            if any(w in t for w in words):
                payload = {"kind": kind, "label": label, "ttl": ttl, "at": time.time(), "text": t[:60]}
                memory.set_state("her_action", json.dumps(payload, ensure_ascii=False), session_id=session_id)
                break
    except Exception:
        pass



def _expire_her_action(session_id: str, now_dt=None):
    """her_action 超过 12 小时就清掉，别把几天前的“回宿舍”塞进此刻。"""
    try:
        raw = memory.get_state(session_id).get("her_action") or ""
        act = json.loads(raw) if raw else {}
        if not act:
            return
        now = now_dt or datetime.datetime.now()
        age = (now.timestamp() - float(act.get("at") or 0)) / 60.0
        if age > 720:
            memory.set_state("her_action", "", session_id=session_id)
    except Exception:
        pass


GREET_RE = re.compile(r"^(早安|早上好|早啊|早呀|早)[。，,！!～~\s]*")


def _is_greeting(his: str) -> bool:
    h = (his or "").strip().rstrip("。.!！~～")
    return h in ("早", "早小满", "早安", "早上好", "早啊", "早呀", "早哇") or (h.startswith("早") and len(h) <= 6)


def _strip_repeat_greeting(his: str, out: str, recent: list[str]) -> str:
    """上一句已经用“早”打过招呼，他又没在问候：别每句都“早。”开头。"""
    if any(w in (his or "") for w in ("早", "早安", "早上好")):
        return out
    if not any(str(r).lstrip().startswith(("早", "早安", "早上好")) for r in recent):
        return out
    m = GREET_RE.match(out or "")
    if not m:
        return out
    rest = (out or "")[m.end():].strip()
    return rest or out


def _repeat_hit(out: str, recent: list[str]) -> tuple[str, list[str]]:
    """out 是否在复述 recent 里刚说过的事：具体主题词或 ≥3 个内容 bigram。"""
    from domain import topics
    best = ""; hits = []
    for r in recent:
        sp = [w for w in topics.TOPIC_WORDS if w in r and w in (out or "")]
        b = sorted(topics._content_bigrams(r) & topics._content_bigrams(out or ""))
        got = list(dict.fromkeys(sp + b[:3]))
        if sp or len(b) >= 3:
            if len(got) > len(hits):
                best, hits = r, got
    return best, hits


def _repeat_recent_fix(msgs, his: str, out: str, session_id: str, now_dt, provider: str) -> str:
    """刚主动说过/上一条说过的事，回复里别重播；重复的“早”去掉；改写失败用最小安全句。"""
    import os as _os
    if _os.environ.get("XIAOMAN_REPEAT_GUARD", "1") in ("0", "false", "no"):
        return out
    h = his or ""; o = out or ""
    if any(w in h for w in ("刚才", "你刚", "重复", "又说", "不是说了", "说过了")):
        return o
    recent = []
    try:
        rm = memory.recent_messages(session_id, 8, with_meta=True)
        asst = [x.get("content") or "" for x in rm if x.get("role") == "assistant" and x.get("content")]
        recent = asst[-2:]
        if not recent:
            recent = [m.get("content") or "" for m in (msgs or []) if m.get("role") == "assistant"][-2:]
        now = now_dt or datetime.datetime.now()
        for pr in memory.recent_proactive(session_id, 2):
            at = float(pr.get("at") or 0)
            if at and now.timestamp() - at <= 45 * 60:
                recent.append(pr.get("content") or "")
    except Exception:
        pass
    recent = [x for x in recent if x]
    if not recent:
        return o
    o = _strip_repeat_greeting(h, o, recent)
    src, hits = _repeat_hit(o, recent)
    if not src:
        return o
    nudge = ("（你刚主动/上一条已经说过“" + src[:26] + "”，现在这句在复述它（" + "、".join(hits[:4]) +
             "）。别重播刚发生的事/这些词；他这句只是打招呼或问事，直接接他；换一句新的、短的；只输出一句。）")
    again = _rewrite(msgs, o, nudge, provider)
    if again:
        again = _strip_repeat_greeting(h, again, recent)
        src2, _ = _repeat_hit(again, recent)
        if not src2:
            return again
    if _is_greeting(h):
        return "早。"
    return o



def _invariant_fix(msgs, his: str, out: str, session_id: str, now_dt, provider: str, m: str, request_id: str,
                   history=None, allow_rewrite: bool = True):
    """统一后置一致性兜底（Reality+Invariants；只 rewrite 一次；失败用安全短句）。返回 (out, info)。

    allow_rewrite=False 时仍跑确定性检查（不花钱），只是不调 LLM 重写（P0-3b：预算不足不能整层跳过）。
    """
    try:
        from application import output_chain as _oc
        def _rw(t, blocks):
            det = "；".join(f"{x.get('code')}({x.get('detail','')[:16]})" for x in blocks[:4])
            return _rewrite(msgs, t, f"（后置一致性检查：{det}。按真实时间/课表/上下文/不重复/不反接/事实改；只输出一句。）", provider)
        out2, vs, act = _oc.review(out, his, history, session_id, kind="reply", now=now_dt,
                                   rewrite=(_rw if allow_rewrite else None),
                                   fallback=_fallback_reply(m, his, request_id), log=False)
        info = {"violations": vs, "action": act, "rewrite_allowed": bool(allow_rewrite)}
        if act == "rewritten" and out2:
            # 台账/审计要记“终稿还剩下什么”，不能把改写前的旧违规当成终稿违规（13:02 冬至误报）
            try:
                _, v2 = _oc.inspect(out2, his, history, session_id, kind="reply", now=now_dt)
                info = {"violations": v2, "action": act, "rewrite_allowed": bool(allow_rewrite),
                        "initial_violations": vs}
            except Exception:
                pass
        return (out2 or out), info
    except Exception as e:  # noqa: BLE001
        return out, {"error": type(e).__name__, "violations": [], "action": "error"}


def _direct_guard(msgs, his: str, out: str, facts: list, session_id: str, provider: str) -> str:
    """QQ direct 路径的轻量语义检查：假记忆/替他说/编新事实的高危说法。"""
    import os
    if os.environ.get("XIAOMAN_DIRECT_GUARD", "1") in ("0", "false", "no"):
        return ""
    t = out or ""
    try:
        evs = memory.recent_events(2, session_id=session_id)
    except Exception:
        evs = []
    has_ctx = bool(facts) or bool(evs)
    if not has_ctx and any(w in t for w in ("我记得", "上次", "你说过", "之前说", "你答应")):
        return _rewrite(msgs, out, "（你并没有查到相关的记忆；别说“我记得/上次/你说过”。只接他刚说的，或说记不清。）", provider)
    if any(w in t for w in ("你就是", "你肯定", "你根本", "你没说", "你心里")):
        return _rewrite(msgs, out, "（别替他补事实/猜他没说的心思；不确定就问一句，或只说你自己。）", provider)
    return ""



NEG_CONFIRM_RE = re.compile(r"不是([^，。！？?！？]{1,8}?)(?:吗|嘛|啊|吧|么)[？?]?")
CORRECTION_OPPS = (
    (("午饭", "中午饭", "中午"), ("今晚", "晚饭", "晚餐", "晚上", "晚间")),
    (("早饭", "早餐", "早上"), ("午饭", "晚饭", "今晚", "晚上", "中午")),
    (("晚饭", "晚餐"), ("午饭", "早饭", "早餐", "今早", "中午")),
    (("今天", "今日"), ("明天", "昨天")),
    (("明天",), ("今天", "昨天")),
    (("昨天",), ("今天", "明天")),
    (("早上",), ("晚上", "中午", "下午")),
    (("晚上",), ("早上", "中午", "下午")),
)


def _correction_flip(x: str, out: str) -> bool:
    t = out or ""
    for a, b in CORRECTION_OPPS:
        if any(w in x or x in w for w in a) and any(w in t for w in b):
            return True
    return False


def _correction_fix(msgs, his: str, out: str, provider: str) -> str:
    """他反问/纠正“不是X吗”= 他说的是 X，不是否认 X；别反着接成相反时间/餐/日子（12-21 午饭→晚上事故）。"""
    import os as _os
    if _os.environ.get("XIAOMAN_CORRECTION_GUARD", "1") in ("0", "false", "no"):
        return ""
    m = NEG_CONFIRM_RE.search(his or "")
    if not m:
        return ""
    x = m.group(1).strip()
    if not x:
        return ""
    t = out or ""
    deny = ("不是" + x in t) or (x in t and any(w in t for w in ("不是", "哪是", "怎么会是", "才不是")))
    if not _correction_flip(x, t) and not deny:
        return ""
    nudge = (f"（他在反问/确认“不是{x}吗”= 他说的是{x}，不是在否认{x}；别反着接成相反的时间/餐/日子。"
             f"先认/答{x}，可简短认错，不要再说成相反的。只输出一句。）")
    again = _rewrite(msgs, t, nudge, provider)
    if again and not _correction_flip(x, again) and ("不是" + x not in again):
        return again
    return f"对，是{x}。"


def _meal_fix(msgs, his: str, out: str, state: dict, now_dt, provider: str) -> str:
    """午饭已经吃完，别在下午两三点还说“刚坐下/还在吃/收摊前/别操心”。"""
    import os
    if os.environ.get("XIAOMAN_MEAL_GUARD", "1") in ("0", "false", "no"):
        return ""
    try:
        now = now_dt or datetime.datetime.now()
        o0 = out or ""
        # 11:00 之后别问“吃早饭没”（除非他自己在说早饭/早上）；这是 12-19 13:47 复发的穿帮
        if now.hour >= 11 and "早饭" in o0 and not any(w in (his or "") for w in ("早饭", "早餐", "早上")):
            nudge = (f"（现在是 {now:%H:%M}，不是早上；别问“吃早饭没”；换成午饭吃了吗/吃过了吗，或接他刚说的；只输出一句。）")
            again = _rewrite(msgs, o0, nudge, provider)
            if again and "早饭" not in again:
                return again
            return "你午饭吃了吗"
        if str((state or {}).get("day_plan_day") or "") != now.date().isoformat():
            return ""
        plan = json.loads((state or {}).get("day_plan") or "{}")
        lunch = str(plan.get("lunch") or "").strip()
        if not lunch or not any(w in lunch for w in ("吃完", "吃了", "回宿舍", "回教室")):
            return ""
        h = his or ""; o = out or ""
        if now.hour < 13:
            return ""
        ask = any(w in h for w in ("几点", "吃了多久", "这么久", "快两点", "两点", "吃完", "吃饭", "在干嘛", "吃了吗"))
        claim = any(w in o for w in ("刚坐下", "刚吃", "还在吃", "吃饭", "吃得慢", "收摊前", "别操心"))
        if not (ask or claim):
            return ""
        nudge = (f"（她午饭是：{lunch}；现在是 {now:%H:%M}。别再说“刚坐下/还在吃/收摊前/别操心/在吃饭”；"
                 "他问几点到食堂就照午饭里的时间说（如十二点多）；照实接：吃完了/回宿舍了/下午有课；别反问他。只输出一句。）")
        return _rewrite(msgs, o, nudge, provider)
    except Exception:
        return ""


def _action_fix(msgs, his: str, out: str, session_id: str, now_dt, provider: str) -> str:
    """她之前说"去打饭"，过了几小时回复还写"刚吃完"：按真实经过时间重写。"""
    import os
    if os.environ.get("XIAOMAN_ACTION_GUARD", "1") in ("0", "false", "no"):
        return ""
    try:
        raw = memory.get_state(session_id).get("her_action") or ""
        act = json.loads(raw) if raw else {}
    except Exception:
        act = {}
    if not act:
        return ""
    now = now_dt or datetime.datetime.now()
    age = (now.timestamp() - float(act.get("at") or 0)) / 60.0
    ttl = float(act.get("ttl") or 60)
    if age <= ttl + 15:
        return ""
    label = act.get("label") or "那件事"
    if "刚" not in (out or ""):
        return ""
    if not any(w in (out or "") for w in (label[:1], "吃", "回", "洗", "下课", "到")):
        return ""
    nudge = (f"（你 {age/60:.1f} 小时前说要去{label}，现在已经过了这么久；不能说“刚”。"
             "用真实经过时间重写：承认拖到现在/中间干了别的/早结束了。只输出一句。）")
    return _rewrite(msgs, out, nudge, provider)


def _auto_deep_stance(his: str, session_id: str, stage: int, now_dt=None) -> str:
    """深话题：按黑箱状态/情境抽一个立场，只占约 35%。"""
    import os
    if os.environ.get("XIAOMAN_DEEP", "1") in ("0", "false", "no"):
        return ""
    try:
        from domain import deep_topics
        topic = deep_topics.detect(his)
        if not topic or int(stage or 0) < 2:
            return ""
        st = memory.get_state(session_id)
        try:
            h = json.loads(st.get("expression_hidden") or "{}")
        except Exception:
            h = {}
        now = now_dt or datetime.datetime.now()
        night = now.hour >= 23 or now.hour < 6
        ctx = {
            "stage": int(stage or 0),
            "his_mood": "难受" if decision_mod.his_feeling(his) else "平静",
            "her_energy": 0.25 if night else 0.7,
            "night": night,
            "sensitive": any(w in (his or "") for w in _EXPR_SENSITIVE),
        }
        import hashlib
        _seed = int(hashlib.sha1(((his or "") + str(int(now.timestamp()) // 1800)).encode()).hexdigest()[:8], 16)
        use_real = os.environ.get("XIAOMAN_REAL_STATE", "1") not in ("0", "false", "no")
        b = deep_topics.pick(topic, ctx, hidden=h, seed=_seed, session_id=session_id, now=now, use_real=use_real)
        try:
            memory.set_state("deep_branch", json.dumps({"topic": topic, "id": b["id"], "label": b["label"]}, ensure_ascii=False), session_id=session_id)
        except Exception:
            pass
        return deep_topics.blend_guide(b, 0.35)
    except Exception:
        return ""


def _ensure_story(his: str, session_id: str, stage: int, now_dt=None):
    """深聊/问过去时，一天最多露一件她的人生故事。"""
    try:
        from domain import her_stories
        if int(stage or 0) < 2 or not her_stories.detect(his):
            return
        now = now_dt or datetime.datetime.now()
        today = now.date().isoformat()
        st = memory.get_state(session_id)
        if str(st.get("last_story_day") or "") == today:
            return
        try:
            seen = json.loads(st.get("her_stories_seen") or "[]")
        except Exception:
            seen = []
        story = her_stories.pick(his, stage, seen=seen, seed=int(now.timestamp()) // 86400)
        if not story:
            return
        seen = list(dict.fromkeys(list(seen) + [story["id"]]))[-80:]
        memory.set_state("her_stories_seen", json.dumps(seen, ensure_ascii=False), session_id=session_id)
        memory.set_state("her_story_now", json.dumps(story, ensure_ascii=False), session_id=session_id)
        memory.set_state("last_story_day", today, session_id=session_id)
    except Exception:
        pass


def _ensure_ownlife(his: str, session_id: str, now_dt=None):
    """她今天的小事要落库：不然"昨天那个快递呢"永远查不到。"""
    try:
        from domain import ownlife
        now = now_dt or datetime.datetime.now()
        today = now.date().isoformat()
        st = memory.get_state(session_id)
        try:
            days = json.loads(st.get("ownlife_days") or "{}")
        except Exception:
            days = {}
        if not isinstance(days, dict):
            days = {}
        if today not in days:
            ev = ownlife.pick_events(now, count=1, his=his)
            if ev:
                days[today] = ev[0]
                for k in sorted(days)[:-14]:
                    days.pop(k, None)
                memory.set_state("ownlife_days", json.dumps(days, ensure_ascii=False), session_id=session_id)
    except Exception:
        pass


def _auto_expression_mode(his: str, session_id: str, now_dt=None) -> str:
    """黑箱常开：每句话先更新隐藏状态，再抽一个表达模式。默认 env 关闭。"""
    try:
        from domain import expression
    except Exception:
        return ""
    try:
        st = memory.get_state(session_id)
        raw = st.get("expression_hidden") or "{}"
        h = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
        h = {k: float(h.get(k, 0) or 0) for k in expression.HIDDEN_KEYS}
        imp = expression.appraise(his)
        for k in expression.HIDDEN_KEYS:
            h[k] = max(-3.0, min(3.0, h[k] + float(imp.get(k, 0))))
        h = expression.decay(h)
        memory.set_state("expression_hidden", json.dumps(h, ensure_ascii=False), session_id=session_id)
        now = now_dt or datetime.datetime.now()
        night = now.hour >= 23 or now.hour < 6
        mood = "低落" if h["hurt"] + h["insecurity"] > 1.2 else ("开心" if h["warmth"] + h["excitement"] > 1.2 else "平静")
        memory.set_state("expression_mood", mood, session_id=session_id)
        t = (his or "").strip()
        ctx = {
            "stage": int(float(st.get("relationship_stage", 0) or 0)),
            "his_mood": "难受" if decision_mod.his_feeling(t) else "平静",
            "her_energy": 0.25 if night else 0.7,
            "night": night,
            "sensitive": any(w in t for w in _EXPR_SENSITIVE),
            "his_style": "很短" if len(t) <= 3 else ("话多/深" if len(t) >= 25 else "正常"),
            "his_disclosure": 0 if len(t) <= 4 else (2 if len(t) >= 30 else 1),
            "mood_carry": mood,
        }
        use_real = os.environ.get("XIAOMAN_REAL_STATE", "1") not in ("0", "false", "no")
        return expression.pick(ctx, hidden=h, session_id=session_id, now=now, use_real=use_real)
    except Exception:
        return ""


def _reply(his: str, history=None, provider=None, plain=False,
           profile=None, subtle=False, now_dt=None, trace=True, session_id="default",
           request_id: str = "", direct: bool = False, image: str | None = None, image_hint: str | None = None,
           expression_mode: str = "", deep_stance: str = "") -> dict:
    provider = provider or default_provider()
    prof = profiles.get(profile) if profile else None
    if profile and not prof:
        raise ValueError(f"unknown profile: {profile}")
    import os as _os
    try:
        _budget_s = float(_os.environ.get("XIAOMAN_TURN_BUDGET", "25"))
    except ValueError:
        _budget_s = 25.0
    deadline = time.time() + _budget_s

    stored_history = recent_messages(session_id, 20, with_meta=True)
    if image:
        stored_history = [h for h in stored_history if not _is_image_meta(h)]
    client_history = _clean_history(history)
    history_source = "server" if stored_history else ("client_bootstrap" if client_history else "empty")
    history = [{"role": h["role"], "content": h["content"]} for h in (stored_history or client_history)]

    state = get_state(session_id)
    _expire_her_action(session_id, now_dt)
    cur_stage = int(prof["stage"]) if prof else int(state.get("relationship_stage", 0) or 0)

    vision_desc = ""; vision_sticker = False; vision_provider = ""; vision_error = ""
    if image:
        try:
            v = vision_analyze(image)
            vision_desc = v.get("description", ""); vision_sticker = bool(v.get("sticker"))
            vision_provider = v.get("provider", "")
        except Exception as exc:
            vision_error = type(exc).__name__
    hint = (image_hint or "").strip()
    if hint == "表情包":
        hint = "sticker"
    if vision_sticker:
        hint = "sticker"          # 表情包不只信通道的 sub_type，识图也判一次
    safety_kind = ""; safety_from = ""
    if not prof:
        safety_kind = safety.classify(his)
        if safety_kind:
            safety_from = "text"
        elif vision_desc:
            safety_kind = safety.classify(vision_desc)
            if safety_kind:
                safety_from = "image"
    if safety_kind == "crisis_check" and safety.profile() != "public":
        # personal：把"半开玩笑的极端话"当普通聊天接；只留痕，不甩安全模板
        memory.record_incident(session_id, safety_kind, 1, his[:40], request_id)
        safety_kind = ""
    if safety_kind:
        resp = safety.response(safety_kind)
        out = resp["reply"]
        rec = _base_rec(session_id, request_id, his, out, "safety", provider, "none",
                        cur_stage, profile, history_source, now_dt)
        rec["safety"] = {"kind": safety_kind, "guard": resp["guard"], "from": safety_from}
        rec["relation"] = {"stage": cur_stage, "profile": profile, "safety": True, "frozen": True}
        rec["review"] = {"pass": True, "issues": [], "failed": False, "safety": safety_kind, "reviewed": False}
        rec["memory_write"] = {"written": False, "reason": "safety"}
        rec["care_task"] = {"skipped": "safety"}
        rec["guard"] = guard_issues(out)
        rec["vision"] = vision_desc
        rec["vision_error"] = vision_error
        if not prof:
            # 危机也要留痕：不记 incident 等于第二天她完全不记得他说过不想活
            memory.record_incident(session_id, safety_kind,
                                   3 if safety_kind == "crisis"
                                   else 2 if safety_kind in ("abuse", "stalking") else 1,
                                   his[:40], request_id)
            memory.add_message_pair(session_id, his, out, request_id=request_id,
                                    meta='{"image":true}' if image else "")
            rec["messages"] = len(recent_messages(session_id, 50))
        if trace: _write_trace(rec)
        memory.complete_turn(session_id, request_id, rec)
        return rec

    m = mode(his, history)
    style = prof["style"] if prof else None
    warm = (not plain) and (style == "warm" if style else cur_stage < 3)
    tool_ctx = {"location": (state.get("location") or "武昌") if not prof and cur_stage >= 2 else "武昌",
                "city": "武汉", "stage": cur_stage,
                "session_id": session_id, "owner_id": memory.owner_of(session_id)}
    tools = run_tools(his, tool_ctx)
    weather = next((t.text for t in tools if t.name == "weather" and t.ok), None)
    now_sleep = now_dt or datetime.datetime.now()
    asleep = sleep_mod.is_asleep(now_sleep)
    if asleep and direct and sleep_mod.mode() == "quiet":
        return _sleep_reply(his, session_id, request_id, m, provider, history_source, cur_stage, profile, trace)
    if not prof:
        _ensure_ownlife(his, session_id, now_dt)
        _ensure_story(his, session_id, cur_stage, now_dt)
    if not expression_mode and os.environ.get("XIAOMAN_EXPRESSION_AUTO", "0") not in ("0", "false", "no"):
        expression_mode = _auto_expression_mode(his, session_id, now_dt)
    if not deep_stance and os.environ.get("XIAOMAN_DEEP", "1") not in ("0", "false", "no"):
        if not prof:
            try:
                memory.set_state("deep_branch", "", session_id=session_id)
            except Exception:
                pass
        deep_stance = _auto_deep_stance(his, session_id, cur_stage, now_dt)
    msgs, facts = build(his, history=history, foundation=True, mode=m, vary=True,
                        provider=provider, warm=warm, subtle=subtle, now_dt=now_dt, session_id=session_id, weather=weather, tools=tools, expression_mode=expression_mode, deep_stance=deep_stance,
                        stage=cur_stage if prof else None,
                        relationship_bg=prof["bg"] if prof else None,
                        overrides={"familiarity": prof["fam"], "trust": prof["trust"]} if prof else None,
                        image_desc=vision_desc or None, image_hint=hint)
    dec_plan = decision_mod.plan(his, m, cur_stage)
    if dec_plan.get("hint"):
        msgs[0]["content"] += "\n\n[这轮] " + dec_plan["hint"]
    if asleep:
        msgs[0]["content"] += sleep_mod.short_prompt()
    prompt_chars = sum(len(x.get("content", "")) for x in msgs)
    model_error = ""
    raw_draft = ""
    try:
        cap = DIRECT_MAX_TOKENS if direct else DRAFT_MAX_TOKENS
        if asleep:
            cap = min(cap, 120)
        draft = llm_chat(msgs, provider=provider, max_tokens=cap, temperature=0.95)
    except Exception as exc:
        # 模型挂了也不能已读不回：退到安全短句，并把失败记进 trace
        draft = ""
        model_error = type(exc).__name__
    raw_draft = draft
    if direct:
        # 终稿直出：原话 + 代码提示词已经喂给模型，不再 polish/review 改写；但硬闸门必须过
        shaped, truncated = shape_info(sanitize(draft))
        out = shaped or _fallback_reply(m, his, request_id)
        out, gate = _gate(out, m, his, request_id)
        half = {"hit": False, "regenerated": False, "text": ""}
        # 模型已经挂了（或返回空）就别拿同一个 provider 反复重试：
        # 罐头短句本身会被 _dead_end/_plan_fix 误判成"待修"，最坏放大到几十次 HTTP。
        if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET:
            if vision_desc or hint:
                half = {"hit": False, "regenerated": False, "text": ""}   # 图/表情包：短反应就够，别被 half_step 硬续梦
            else:
                half = _half_step(msgs, out, his, provider, dec_plan)
            if half["text"]:
                out = half["text"]
                out, gate = _gate(out, m, his, request_id)
            if not gate["blocked"] and _budget_ok(deadline):
                fixed = _comfort_fix(msgs, his, out, provider, session_id=session_id, now_dt=now_dt)
                if fixed and fixed != out:
                    out = fixed
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, comfort=True)
            if not gate["blocked"] and _budget_ok(deadline):
                planned = _plan_fix(msgs, his, out, state, provider)
                if planned and planned != out:
                    out = planned
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, plan=True)
            if not gate["blocked"] and _budget_ok(deadline):
                seen = _image_fix(msgs, vision_desc, out, provider)
                if seen and seen != out:
                    out = seen
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, image=True)
            if not gate["blocked"] and __import__("os").environ.get("XIAOMAN_TOPIC_PREGEN", "1") in ("0", "false", "no"):
                varied = _topic_fix(msgs, his, out, provider)
                if varied and varied != out:
                    out = varied
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, topic=True)
            if not gate["blocked"] and _budget_ok(deadline):
                fixed = _assume_fix(msgs, his, out, provider)
                if fixed and fixed != out:
                    out = fixed
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, assume=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                asked = _question_fix(msgs, his, out, provider)
                if asked and asked != out:
                    out = asked
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, question=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                back = _backchannel_fix(msgs, his, out, provider)
                if back and back != out:
                    out = back
                    out, gate = _gate(out, m, his, request_id)      # P0-2：采纳改写后必须重过安全闸
                    half = dict(half, backchannel=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline) and not vision_desc and not hint:
                cont = _continuation_fix(msgs, his, out, provider)
                if cont and cont != out:
                    out = cont
                    out, gate = _gate(out, m, his, request_id)      # P0-2：采纳改写后必须重过安全闸
                    half = dict(half, continuation=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                timed = _time_fix(msgs, his, out, now_dt, provider)
                if timed and timed != out:
                    out = timed
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, time=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                corr = _correction_fix(msgs, his, out, provider)
                if corr and corr != out:
                    out = corr
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, correction=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                rep = _repeat_care_fix(msgs, his, out, provider)
                if rep and rep != out:
                    out = rep
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, repeat_care=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                woke = _wake_fix(msgs, his, out, now_dt, provider)
                if woke and woke != out:
                    out = woke
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, wake=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                awake = _awake_fix(msgs, his, out, session_id, now_dt, provider)
                if awake and awake != out:
                    out = awake
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, awake=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                rep2 = _repeat_recent_fix(msgs, his, out, session_id, now_dt, provider)
                if rep2 and rep2 != out:
                    out = rep2
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, repeat_recent=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                owned = _own_it_fix(msgs, his, out, session_id, now_dt, provider)
                if owned and owned != out:
                    out = owned
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, own_it=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                ans = _answer_first_fix(msgs, his, out, provider)
                if ans and ans != out:
                    out = ans
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, answer_first=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                clear = _clarify_fix(msgs, his, out, provider)
                if clear and clear != out:
                    out = clear
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, clarify=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                naged = _nag_fix(msgs, his, out, provider)
                if naged and naged != out:
                    out = naged
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, nag=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                classed = _class_fix(msgs, his, out, now_dt, provider)
                if classed is not None and classed != out:
                    out = classed
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, class_time=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                acted = _action_fix(msgs, his, out, session_id, now_dt, provider)
                if acted and acted != out:
                    out = acted
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, action=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                mealed = _meal_fix(msgs, his, out, state, now_dt, provider)
                if mealed and mealed != out:
                    out = mealed
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, meal=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                guarded = _direct_guard(msgs, his, out, facts, session_id, provider)
                if guarded and guarded != out:
                    out = guarded
                    out, gate = _gate(out, m, his, request_id)
                    half = dict(half, direct_guard=True)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET and _budget_ok(deadline):
                ctx = "\n".join(f"{'他' if x.get('role')=='user' else '她'}：{(x.get('content') or '')[:40]}"
                                 for x in recent_messages(session_id, 8)[-6:])
                ctx = f"现在 {now_sleep:%Y-%m-%d %H:%M}\n" + ctx
                know = [str((f or {}).get('summary') or (f or {}).get('name') or '')
                        for f in (facts or [])][:8]
                fab = _fabrication_guard(msgs, his, out, know, ctx, provider)
                if fab:
                    half = dict(half, fabrication=fab)
                    if fab.get("blocked"):
                        out = _fallback_reply(m, his, request_id)
                        out, gate = _gate(out, m, his, request_id)
                    elif fab.get("rewritten") and fab.get("text"):
                        out = fab["text"]
                        out, gate = _gate(out, m, his, request_id)
            if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET:
                inv_out, inv_info = _invariant_fix(msgs, his, out, session_id, now_dt, provider, m, request_id, history,
                                                   allow_rewrite=_budget_ok(deadline))
                half = dict(half, invariants=inv_info)       # 无论是否改写都留痕（P1-5）
                if inv_out and inv_out != out:
                    out = inv_out
                    out, gate = _gate(out, m, his, request_id)
        if not prof:
            memory.add_message_pair(session_id, his, out, request_id=request_id,
                                    meta='{"image":true}' if image else "")
        st = stage_now(now_dt.date() if now_dt else None)
        recent = [x["id"] for x in facts]
        if prof:
            rel = {"stage": cur_stage, "profile": profile, "manual": True}
            mem = {"written": False, "reason": "profile"}
            care = None
            promise = None
            ev_mem = {"written": False, "reason": "profile"}
        else:
            rel = relationship_tick(his, session_id, request_id) if memory.claim_effect(session_id, request_id, "relationship") else _relation_snapshot(session_id)
            mem = auto_remember(his, session_id) if memory.claim_effect(session_id, request_id, "auto_memory") else {"written": False, "reason": "duplicate_request"}
            ev_mem = _remember_event(his, out, session_id, request_id, dec_plan,
                                     model_error=model_error, gate=gate,
                                     fallback=(out in _SAFE_REPLY_SET), now_dt=now_dt)
            care = care_schedule(his, session_id) if memory.claim_effect(session_id, request_id, "care") else {"skipped": "duplicate_request"}
            promise = promise_schedule(his, session_id) if memory.claim_effect(session_id, request_id, "promise") else None
            if memory.claim_effect(session_id, request_id, "archive"):
                memory.archive_messages(session_id, MESSAGE_ARCHIVE_KEEP)
        rec = {"at": time.time(), "session_id": session_id, "request_id": request_id or None,
               "his": his, "reply": out, "facts": recent, "stage": st, "mode": m,
               "decision": decision_mod.record(his, m, cur_stage),
               "decision_plan": dec_plan,
               "model": provider, "requested_model": provider, "history_source": history_source,
               "relation": rel,
               "rewrite_adopted": half.get("regenerated", False),
               "half_step": half,
               "invariants": half.get("invariants") or {},
               "fabrication": half.get("fabrication") or {},
               "q_marks": (out or "").count("？") + (out or "").count("?"),
               "review": {"pass": not gate["blocked"], "issues": [], "failed": False,
                          "reviewed": False, "skipped": "direct", "gate": gate},
               "recheck_failed": False, "review_fallback": bool(model_error or gate["blocked"]),
               "tools": [{"name": t.name, "ok": t.ok, "text": t.text} for t in tools],
               "memory_write": mem, "event_write": ev_mem, "care_task": care, "promise_task": promise,
               "messages": len(recent_messages(session_id, 50)),
               "guard": gate["guard"], "model_error": model_error,
               "chars": len(out), "reply_chars": len(out), "prompt_chars": prompt_chars,
               "truncated": truncated,
               "final_mode": "direct", "vision": vision_desc, "vision_provider": vision_provider,
               "vision_error": vision_error, "image_hint": hint}
        if asleep:
            rec["sleep"] = {"mode": sleep_mod.mode()}
        _write_case(rec, raw_draft)
        if trace: _write_trace(rec)
        memory.complete_turn(session_id, request_id, rec)
        return rec
    if m in ("emotional", "planning"):
        draft = polish(draft, his, history, provider=provider)
    used_provider = provider
    if cur_stage >= 3:
        try:
            draft = soft_apply(draft, his, cur_stage)
            used_provider = "doubao-pro"
        except Exception:
            pass
    review_events = [] if prof else None
    rev = review(draft, his, cur_stage, events=review_events, facts=facts, provider=provider, session_id=session_id)
    adopted = False
    if rev.get("rewrite") and not rev.get("failed"):
        cand = shape(rev["rewrite"])
        rev2 = review(cand, his, cur_stage, events=review_events, facts=facts, provider=provider, session_id=session_id)
        if not rev2.get("failed") and rev2.get("pass", False) and not rev2.get("issues"):
            draft = cand
            rev = rev2
            adopted = True
        elif rev2.get("failed"):
            rev = dict(rev, recheck="failed")
    review_passed = not rev.get("failed") and rev.get("pass", False) and not rev.get("issues")
    fallback = (not review_passed and not adopted) or not (draft or "").strip()
    if fallback:
        draft = _fallback_reply(m, his, request_id)
    shaped, truncated = shape_info(sanitize(draft))
    out = shaped or _fallback_reply(m, his, request_id)
    out, gate = _gate(out, m, his, request_id)
    rev = dict(rev, reviewed=True, gate=gate)
    inv_info = {}
    if not gate["blocked"] and not model_error and out not in _SAFE_REPLY_SET:
        inv_out, inv_info = _invariant_fix(msgs, his, out, session_id, now_dt, provider, m, request_id, history)
        if inv_out and inv_out != out:
            out = inv_out
            out, gate = _gate(out, m, his, request_id)

    if not prof:
        memory.add_message_pair(session_id, his, out, request_id=request_id,
                                meta='{"image":true}' if image else "")

    st = stage_now(now_dt.date() if now_dt else None)
    recent = [x["id"] for x in facts]
    if prof:
        rel = {"stage": cur_stage, "profile": profile, "manual": True}
        mem = {"written": False, "reason": "profile"}
        care = None
        promise = None
        ev_mem = {"written": False, "reason": "profile"}
    else:
        rel = relationship_tick(his, session_id, request_id) if memory.claim_effect(session_id, request_id, "relationship") else _relation_snapshot(session_id)
        mem = auto_remember(his, session_id) if memory.claim_effect(session_id, request_id, "auto_memory") else {"written": False, "reason": "duplicate_request"}
        ev_mem = _remember_event(his, out, session_id, request_id, dec_plan,
                                 model_error=model_error, gate=gate,
                                 fallback=(fallback or out in _SAFE_REPLY_SET), now_dt=now_dt)
        care = care_schedule(his, session_id) if memory.claim_effect(session_id, request_id, "care") else {"skipped": "duplicate_request"}
        promise = promise_schedule(his, session_id) if memory.claim_effect(session_id, request_id, "promise") else None
        if memory.claim_effect(session_id, request_id, "archive"):
            memory.archive_messages(session_id, MESSAGE_ARCHIVE_KEEP)

    rec = {"at": time.time(), "session_id": session_id, "request_id": request_id or None,
           "his": his, "reply": out, "facts": recent, "stage": st, "mode": m,
           "model": used_provider, "requested_model": provider, "history_source": history_source,
           "relation": rel, "rewrite_adopted": adopted,
           "review": rev, "recheck_failed": rev.get("recheck") == "failed",
           "review_fallback": fallback or gate["blocked"], "invariants": inv_info,
           "tools": [{"name": t.name, "ok": t.ok, "text": t.text} for t in tools],
           "memory_write": mem, "event_write": ev_mem, "care_task": care, "promise_task": promise,
           "messages": len(recent_messages(session_id, 50)),
           "guard": gate["guard"], "model_error": model_error,
           "chars": len(out), "reply_chars": len(out), "prompt_chars": prompt_chars,
           "truncated": truncated,
           "vision": vision_desc, "vision_provider": vision_provider,
           "vision_error": vision_error, "image_hint": hint}
    _write_case(rec, raw_draft)
    if trace:
        _write_trace(rec)
    memory.complete_turn(session_id, request_id, rec)
    return rec
