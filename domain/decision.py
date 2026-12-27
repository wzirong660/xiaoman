"""每轮决策记录 + 生成前决策提示。

`record()` 只记录、不干预；`plan()` 会往提示词加一行 [这轮]。
本模块是这些判断的**唯一出处**：COMFORT_WORDS / PAINT_WORDS / his_feeling 都定义在这里，
turn_service 只引用不重定义——之前提示词层和事后兜底各有一份词表，同一条规则两处实现，
迁移时无法判断谁说了算。
"""
from __future__ import annotations
import re
from domain import voice, playbook

SHORT_HIS = 3          # 他这句话很短 → 她也短

COMFORT_WORDS = ("难受", "失败", "撑不住", "崩溃", "想哭", "委屈", "孤单", "孤独", "不在了",
                 "不想活", "想死", "难过", "心里空", "没意思", "烦", "累", "没劲", "不开心",
                 "心情不好", "心情差", "提不起劲", "扛不住")
PAINT_WORDS = ("画", "画室", "颜料", "松节油", "钛白", "速写", "素描", "调色", "笔触",
               "美院", "形准", "稿", "静物")
# 指向她/别人的说法不算他在说自己的难受："你是不是画烦了""你烦不烦"
_NOT_HIM = ("你", "她", "他", "吗", "呢", "是不是", "？", "?")

_EMO_RE = re.compile("(我|俺)[^。！？!?]{0,8}(" + "|".join(COMFORT_WORDS) + ")")


def his_feeling(t: str) -> bool:
    """他这句是不是在说"他自己"难受。

    不要求句子里出现"我"：中文说难受常常不带主语（"今天好累""累死了""心情不好"），
    之前 plan() 用 `"我" in t` 做前置条件，把最高频的表达全漏了，
    其中"今天好累"正是 docs/10 的验收探针第一条。
    """
    t = (t or "").strip()
    if not any(w in t for w in COMFORT_WORDS):
        return False
    if _EMO_RE.search(t):
        return True
    if any(w in t for w in _NOT_HIM):
        return False
    return len(t) <= 12


def record(his: str, mode: str = "daily", stage: int = 1, intent: str = "") -> dict:
    t = (his or "").strip()
    intent = intent or playbook.detect(t)
    tone, _ = voice.pick(t, mode, stage, intent)
    is_question = any(q in t for q in ("？", "?"))
    return {
        "act": "reply_short" if len(t) <= SHORT_HIS else "reply",
        "route": mode or "daily",
        "intent": intent or "",
        "tone": tone,
        "stage": int(stage or 0),
        # 这轮适不适合反问他（他给了事实/情绪，且不是已经在问他）
        "ask_allowed": (not is_question) and len(t) > SHORT_HIS,
        # 这轮适不适合带自己的事（日常/情绪，且他给了内容）
        "own_topic": mode in ("daily", "emotional") and len(t) > 0,
        # 连发由 adapter 决定；这里只留位，避免以后改字段
        "burst": False,
    }


def plan(his: str, mode: str = "daily", stage: int = 1) -> dict:
    """生成前先算这轮要点，给提示词加一行"这轮注意"；后续再把兜底搬到这里。

    返回里带 comfort / short 两个布尔，供 turn_service 的 _dead_end 消费：
    plan 说"别追问"的同一轮，事后兜底不能再逼她"补一个真问题"——那是同轮对冲。
    """
    t = (his or "").strip()
    intent = playbook.detect(t)
    tone, _ = voice.pick(t, mode, stage, intent)
    comfort = intent == "comfort" or his_feeling(t)
    short = 0 < len(t) <= SHORT_HIS
    hints = []
    if comfort:
        hints.append("他在说自己的难受：先接住，不分析、不列建议")
    elif mode == "emotional":
        hints.append("顺着他的情绪，别急着给方案")
    if not any(w in t for w in PAINT_WORDS):
        # 正向指令：裸否定"别提画"对模型基本无效，还会把"画"放回上下文
        hints.append("这轮先聊他的事，或你自己的课/吃的/室友/猫/手机/钱")
    # 短句规则让位给情绪："我难受"也是三个字，这时候要接住，不是要更短、更不是不许问
    if short and not comfort:
        hints.append("他这句很短：你也短，别追问")
    return {"tone": tone, "intent": intent, "comfort": comfort, "short": short and not comfort,
            "hint": "；".join(hints)}
