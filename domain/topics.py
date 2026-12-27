"""话题/主题：识别“画室/静物/画画”等，控制她别天天画画。

2026-12-19 用户反馈：“怎么感觉又每天都在画画的，特别是自己给我发消息。”
- 日计划：最近 3 天画了 ≥2 天（或近 7 天 ≥3 天）→ 今天不排画室/静物/改画；
- 主动消息：最近主动消息里出现过画 → 这次必须换非画画主题；改不过来就不发。
"""
from __future__ import annotations

PAINT_WORDS = (
    "画室", "静物", "改画", "画画", "画布", "素描", "速写", "头像单", "颜料", "构图", "调色",
    "笔触", "画架", "画板", "起形", "上调子", "改到一半", "画到一半", "画完", "改完", "画了",
    "画得", "画坏", "画废", "这张画", "那张画", "罐口", "陶罐", "瓶肩", "松节油", "画稿",
    "灰调", "静物课", "油画课", "美术史", "陈老师", "交画", "评图",
    "油画", "写生", "临摹", "作品集", "画到", "改画", "静物改", "改到", "画起来",
)

# 课内美术 vs 课外画：冷却只数“课外画”，否则周一到周五有美术课就永远冷却。
COURSE_ART_WORDS = ("素描课", "油画课", "静物课", "美术史", "油画材料技法", "艺术实践", "陈老师", "评图", "交作业")
STUDIO_WORDS = (
    "画室", "静物", "改画", "静物改", "画架", "画布", "头像单", "灰调", "起形", "上调子", "调色",
    "笔触", "构图", "颜料", "松节油", "画到", "改到", "画完", "改完", "画坏", "画废", "写生", "临摹",
    "作品进度", "交画", "画稿", "这张画", "那张画", "罐口", "陶罐", "瓶肩", "画起来", "油画", "素描",
)

CATS = (
    ("dream", ("梦见", "梦到", "做梦")),
    ("paint", PAINT_WORDS),
    ("food", ("食堂", "吃", "饭", "面", "奶茶", "土豆丝", "盖饭", "早饭", "午饭", "晚饭", "饿了", "辣", "咸", "酸", "喝")),
    ("cat", ("猫", "年糕", "橘猫")),
    ("family", ("家里", "我妈", "我爸", "外婆", "家人", "宜昌", "寄回家")),
    ("friend", ("阿禾", "室友", "小唐", "朋友", "同学", "学长", "学姐", "群里", "社团")),
    ("money", ("钱", "省", "花", "贵", "便宜", "二手", "工资", "兼职", "画布涨价", "没钱")),
    ("outing", ("江滩", "江边", "出门", "逛", "散步", "昙华林", "江汉路", "街头", "公园", "超市")),
    ("school", ("上课", "课", "老师", "作业", "小组", "PPT", "综测", "考试", "四级", "六级", "期末", "图书馆", "点名", "教室")),
    ("weather", ("天气", "下雨", "风", "冷", "热", "太阳", "阴天")),
    ("thought", ("突然想", "想通", "觉得", "心情", "烦", "累", "没劲", "开心", "难过")),
)


def is_paint(text: str) -> bool:
    t = str(text or "")
    return any(w in t for w in PAINT_WORDS)


def is_studio_paint(text: str) -> bool:
    """课外画：去掉美术课/老师/评图等课程词后，再看画室/静物/画布/改画等。"""
    t = str(text or "")
    for c in COURSE_ART_WORDS:
        t = t.replace(c, "")
    return any(w in t for w in STUDIO_WORDS)


def topic(text: str) -> str:
    t = str(text or "")
    for name, words in CATS:
        if any(w in t for w in words):
            return name
    return "other"


def plain_list(items) -> list[str]:
    out = []
    for x in items or []:
        s = str(x or "").strip()
        if s and s not in out:
            out.append(s)
    return out


def dayplan_from_state(state: dict | None) -> dict:
    import json
    try:
        v = (state or {}).get("day_plan")
        d = json.loads(v) if isinstance(v, str) and v.strip() else (v or {})
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def nonpaint_candidates(plan: dict | None, limit: int = 5) -> list[str]:
    """从今天的日计划里挑非画画的素材：self_pick / note / evening / campus / lunch / events。"""
    p = plan or {}
    out = []
    for k in ("self_pick", "note", "evening", "campus", "lunch", "future", "morning", "afternoon"):
        v = str(p.get(k) or "").strip()
        if v and not is_paint(v):
            out.append(v)
    for x in p.get("events") or []:
        s = str(x or "").strip()
        if s and not is_paint(s):
            out.append(s)
    return plain_list(out)[:limit]


def paint_cooldown(life_days: dict | None, day: str) -> bool:
    """最近 3 天里画了 ≥2 天，或近 7 天画了 ≥3 天 → 今天不排画画。"""
    life = life_days if isinstance(life_days, dict) else {}
    keys = sorted(k for k in life if str(k) < day)
    last3 = keys[-3:]
    last7 = keys[-7:]
    p3 = sum(1 for k in last3 if is_studio_paint(life.get(k)))
    p7 = sum(1 for k in last7 if is_studio_paint(life.get(k)))
    return p3 >= 2 or p7 >= 3


def recent_paint_count(texts: list[str] | None, n: int = 2) -> int:
    return sum(1 for x in (texts or [])[-n:] if is_paint(x))


def proactive_needs_nonpaint(recent_texts: list[str] | None, draft: str) -> bool:
    """草稿又是画画、且最近 3 条主动里也有画 → 需要改成非画画（改不动就不发）。"""
    if not is_paint(draft):
        return False
    return recent_paint_count(recent_texts, 3) >= 1


TOPIC_WORDS = (
    "奶茶", "奶皮", "江边", "土豆丝", "静物", "画室", "画架", "画布", "电磁炉", "洗衣服", "桌子", "追剧", "PPT",
    "小组", "烤肠", "辣条", "凉虾", "年糕", "食堂", "外卖", "风筝", "遛狗", "傍晚", "雨", "雪", "兼职", "头像",
)
STOP_BIGRAMS = {
    "今天", "明天", "昨天", "现在", "已经", "有点", "时候", "回来", "宿舍", "自己", "一个", "没有", "不是", "就是",
    "什么", "这个", "那个", "我们", "你们", "他们", "上午", "下午", "晚上", "中午", "早上", "起来", "一下", "还是",
    "可能", "觉得", "知道", "真的", "感觉", "因为", "所以", "然后", "但是", "不过", "还有", "会儿", "这会儿", "刚刚",
    "准备", "开始", "出门", "回家", "吃了", "吃的", "买的", "去了", "看到", "一起", "出来", "进去", "手机", "东西",
    "事情", "地方", "可以", "应该", "很多", "一点", "过去", "下去", "回宿舍", "在宿舍", "在食堂", "这会儿", "那会儿",
}


def _content_bigrams(text: str) -> set[str]:
    import re
    t = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", str(text or ""))
    return {t[i:i + 2] for i in range(len(t) - 1)} - STOP_BIGRAMS


def proactive_repeat_terms(recent_texts: list[str] | None, draft: str) -> list[str]:
    """刚写的主动消息是否在重复今天已经主动说过的具体事/物（奶茶/江边/土豆丝…）。"""
    recent = "；".join(plain_list(recent_texts))
    d = str(draft or "")
    if not recent or not d:
        return []
    specific = [w for w in TOPIC_WORDS if w in recent and w in d]
    shared = sorted(_content_bigrams(recent) & _content_bigrams(d))
    if specific or len(shared) >= 2:
        return sorted(set(specific) | set(shared[:3]))
    return []


def future_plan_terms(plan: dict | None, now=None, draft: str | None = None) -> list[str]:
    """现在还不到、不能提前说成“刚发生”的日计划时段（如上午说傍晚的江边/奶茶）。draft 给了就只返回撞上的词。"""
    import datetime as _dt
    p = plan or {}
    now = now or _dt.datetime.now()
    h = now.hour + now.minute / 60.0
    if h < 12:
        keys = ("lunch", "afternoon", "evening", "outing", "self_pick")
    elif h < 16.5:
        keys = ("evening", "outing", "self_pick")
    else:
        keys = ("future",)
    text = "；".join(str(p.get(k) or "") for k in keys)
    if h < 16.5:
        for x in p.get("events") or []:
            sx = str(x or "")
            if any(w in sx for w in ("傍晚", "晚上")):
                text += "；" + sx
    words = sorted({w for w in TOPIC_WORDS if w in text})
    if draft is None:
        return words
    d = str(draft or "")
    hit = [w for w in words if w in d]
    shared = sorted(_content_bigrams(text) & _content_bigrams(d)) if len(words) < 2 else []
    return sorted(set(hit) | set(shared[:2]))


def proactive_variety(recent_texts: list[str] | None, plan: dict | None, now=None) -> str:
    texts = plain_list(recent_texts)[-3:]
    force = recent_paint_count(texts, 3) >= 1
    lines = ["\n[主动·主题轮换]"]
    if texts:
        lines.append("- 你最近主动发过：" + "；".join(t[:32] for t in texts))
    if force:
        lines.append("- 最近主动消息里已经说过画室/静物/画画；**这次必须是完全不画画的主题**：不要出现画室、静物、改画、画布、画架、画画、素描、颜料、陈老师、交画、作品进度。")
    else:
        lines.append("- 这次尽量别和上一条同主题（尤其别每天都报备画室/静物/画画）；换一件今天真实发生的生活。")
    import datetime as _dt
    now = now or _dt.datetime.now()
    h = now.hour + now.minute / 60.0
    phase = "上午" if h < 12 else ("下午" if h < 17 else "傍晚/晚上")
    lines.append(f"- 现在是 {now.strftime('%H:%M')}（{phase}）。**还没发生的事不许说成刚发生/正在发生**。")
    fut = future_plan_terms(plan, now=now)
    if fut:
        lines.append("- 现在还没到、这次不许提的时段内容：" + "、".join(fut[:8]))
    said = [w for w in TOPIC_WORDS if any(w in t for t in plain_list(recent_texts))]
    if said:
        lines.append("- 今天你已经主动说过的具体事/物（**换时间/换说法都不许再说**）：" + "、".join(said[:10]))
    cand = nonpaint_candidates(plan)
    if cand:
        lines.append("- 今天可用的非画画素材（挑一件、别照抄、别全说）：" + "；".join(cand))
    else:
        lines.append("- 今天可用的非画画素材：吃的/猫/室友/家里/钱/二手/追剧/课/朋友/看到的事/想法/情绪（挑一件真实有的）。")
    lines.append("- 也可以只说一句想法/情绪/看到的东西，不报备在干嘛；一条只说一件事。")
    return "\n".join(lines)


def paint_switch_nudge(recent_texts: list[str] | None, plan: dict | None) -> str:
    cand = nonpaint_candidates(plan)
    hint = ("；".join(cand[:3]) if cand else "吃的/猫/室友/家里/钱/二手/追剧/课/朋友/看到的事/想法")
    return ("（你刚才又写了画室/静物/画画；最近主动消息里已经说过画，今天已经画得够多了。"
            "别再说画；换成今天非画画的一件小事，比如：" + hint +
            "。只输出一句陈述句，不提问、不报备画画；如果实在没有可说的，就只写一句真的想法/情绪。）")
