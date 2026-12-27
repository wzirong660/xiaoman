"""半自动记忆：只记他明确说出的稳定事实；情绪/关系/钱/前任不自动记。

事件级记忆（这一轮发生了什么、评价/需要/影响/立场/披露）在 domain.event_memory；
两者并存：事实写 entities(kind='his_fact')，事件写 events(source='对话')，互不覆盖。
"""
from __future__ import annotations
import re
from domain.memory import add_his_fact, his_facts

TOPICS = (
    "示例市","云南","成都","北京","上海","武汉","宜昌","重庆","深圳","广州","杭州","南京","西安",
    "工作","上班","上学","大学","学校","专业","油画","画画","写诗","拍照","摄影","随笔","游戏",
    "猫","狗","宠物","跑步","健身","咖啡","茶","烟","酒","熬夜","早起","做饭","看书","电影","音乐","旅行",
    "单独居住","一个人住","住的地方","宿舍","租房",
)
QUESTION = ("哪","什么","吗","呢","怎么","为什么","多少","谁","咋")
SENSITIVE = ("前女友","前男友","前任","分手","借钱","还钱","工资","负债","欠钱","自杀","抑郁","癌症",
             "家暴","吵架","吃醋","出轨","裸照","约炮","强奸","打我","杀")
STATE = ("累","难受","烦","困","饿","开心","难过","生气","害怕","孤独","想","觉得","希望","准备","要")
SELF = ("我在","我住","我来自","我是","我叫","我做","我学","我养","我喜欢","我爱","我常","我每天","我平时","我最近","我正在","我今天","我现在","我不抽烟","我不喝酒","我会","我有")
THIRD_PARTY = ("朋友","同事","同学","室友","老师","老板","家人","妈妈","爸爸","哥哥","姐姐","弟弟","妹妹","他","她")

NAME_RE = re.compile(r"^我(?:的名字)?叫([\u4e00-\u9fa5A-Za-z0-9_·]{1,20})$")
PLACE = r"[\u4e00-\u9fa5A-Za-z]{2,20}"
VALUE = r"[\u4e00-\u9fa5A-Za-z]{1,30}"
ROLE_WORDS = ("学生","老师","医生","程序员","设计师","编辑","作者","机器人")


def _clause(text: str):
    m = re.search(r"我[^。！？!?；;\n]{2,80}", text or "")
    return m.group(0).strip() if m else ""


def _triggers(text: str):
    hits = [x for x in TOPICS if x in (text or "")]
    return list(dict.fromkeys(hits))[:4]


def _extract(t: str):
    """从第一人称稳定陈述里抽一个结构化事实。"""
    s = t.strip().rstrip("。.!！")
    m = NAME_RE.fullmatch(s)
    if m:
        v = m.group(1)
        if not any(x in v for x in ROLE_WORDS):
            return {"fact": f"他叫{v}", "triggers": [v, "名字", "叫什么"], "attr": "name"}

    m = re.search(rf"我(?:老家|家)(?:在|是)({PLACE})", t)
    if m:
        v = m.group(1)
        return {"fact": f"他老家在{v}", "triggers": [v, "老家", "家乡", "来自"], "attr": "hometown"}

    m = re.search(rf"我(?:最近|现在|平时)?在({PLACE}?)(工作|上班|实习)", t)
    if m and m.group(1):
        place, verb = m.group(1), m.group(2)
        return {"fact": f"他在{place}{verb}", "triggers": [place, verb, "工作", "上班"], "attr": "work"}

    m = re.search(rf"我(?:最近|现在|平时)?在({PLACE}?)(读书|上学|念书|读研)", t)
    if m and m.group(1):
        place, verb = m.group(1), m.group(2)
        return {"fact": f"他在{place}{verb}", "triggers": [place, verb, "学校", "上学"], "attr": "study"}

    m = re.search(rf"我(?:住在|家在)({PLACE})", t)
    if m:
        v = m.group(1)
        return {"fact": f"他住在{v}", "triggers": [v, "住", "住在", "哪里"], "attr": "residence"}

    m = re.search(r"我(?:养|有)(?:了)?(?:一?只|一?条)?(猫|狗|宠物)", t)
    if m:
        v = m.group(1)
        return {"fact": f"他养{v}", "triggers": [v, "宠物"], "attr": f"pet:{v}"}

    m = re.search(rf"我不喜欢({VALUE})", t)
    if m and not m.group(1).startswith(("你","他","她")):
        v = m.group(1)
        return {"fact": f"他不喜欢{v}", "triggers": [v, "不喜欢"], "attr": f"dislike:{v}"}

    m = re.search(rf"我(?:平时|最近)?喜欢({VALUE})", t)
    if m and not m.group(1).startswith(("你","他","她")):
        v = m.group(1)
        return {"fact": f"他喜欢{v}", "triggers": [v, "喜欢"], "attr": f"like:{v}"}

    m = re.search(r"我不(抽烟|喝酒|熬夜|吃辣|喝咖啡|玩游戏)", t)
    if m:
        v = m.group(1)
        return {"fact": f"他不{v}", "triggers": [v], "attr": f"habit:{v}"}

    m = re.search(rf"我(每天|常常|经常|平时)({VALUE})", t)
    if m:
        adv, v = m.group(1), m.group(2)
        if not any(x in v for x in STATE):
            return {"fact": f"他{adv}{v}", "triggers": [v, adv], "attr": f"habit:{v}"}
    return None


def remember(text: str, session_id: str = "default", source: str = "auto") -> dict:
    """返回 {written, id, text, triggers, attr, reason}；不改关系。"""
    t = (text or "").strip()
    if not t or len(t) > 120:
        return {"written": False, "reason": "empty_or_long"}
    if t.startswith("我们") or any(q in t for q in QUESTION):
        return {"written": False, "reason": "question"}
    if any(x in t for x in SENSITIVE):
        return {"written": False, "reason": "sensitive"}
    if any(x in t for x in THIRD_PARTY):
        return {"written": False, "reason": "third_party"}
    extracted = _extract(t)
    if extracted:
        fact, triggers, attr = extracted["fact"], extracted["triggers"], extracted["attr"]
    else:
        if not any(t.startswith(x) or x in t for x in SELF):
            return {"written": False, "reason": "not_self_disclosure"}
        clause = _clause(t)
        if not clause:
            return {"written": False, "reason": "no_clause"}
        # 纯情绪/当下状态不自动记
        if any(x in clause for x in STATE) and not any(x in clause for x in ("我常","我每天","我平时","我喜欢","我养","我住","我在")):
            return {"written": False, "reason": "state"}
        triggers = _triggers(clause)
        if not triggers:
            return {"written": False, "reason": "no_trigger"}
        fact = "他" + clause[1:].strip()
        attr = ""
    for old in his_facts(session_id, include_superseded=True):
        if old.get("summary") == fact:
            return {"written": False, "reason": "duplicate", "id": old.get("id")}
    fid = add_his_fact(fact, triggers, source=source, session_id=session_id, attr=attr)
    return {"written": True, "id": fid, "text": fact, "triggers": triggers, "attr": attr, "reason": "ok"}
