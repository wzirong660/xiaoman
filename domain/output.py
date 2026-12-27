"""输出层：去动作描写、限制气泡数、保持短。"""
import re

ACTION = re.compile(r"（[^）]*）|\([^)]*\)|【[^】]*】|『[^』]*』")
# 答题式起手：像在考试/客服，不像随口说话
_PREFACE = (
    re.compile(r"^(?:啊|嗯|诶|哎|哦|呃)[，,、\s…\.。]*(?:(?:这|那)?个?问题(?:有点|挺|好|很)?大|这问题|这个问题)[。！？!?…\.\s]*(?:(?:我)?(?:得)?(?:想|想想|想一下|想啊)[。！？!?…\.。,\s]*)?"),
    re.compile(r"^(?:啊|嗯|诶|哎|哦|呃)[，,、\s…\.。]*(?:我)?(?:得)?(?:想|想想|想一下)[啊…\.。,\s]*"),
    re.compile(r"^(?:这|那)?个?问题(?:有点|挺|好|很)?大[。！？!?…\.\s]*(?:(?:我)?(?:得)?(?:想|想想|想一下|想啊)[。！？!?…\.。,\s]*)?"),
    re.compile(r"^啊?刚说岔了[，,]\s*"),
)


def strip_ai_preface(t: str) -> str:
    t = (t or "").lstrip()
    changed = True
    while changed and t:
        changed = False
        for rx in _PREFACE:
            n = rx.sub("", t, count=1)
            if n != t:
                t = n.lstrip(); changed = True
    return t
SPLIT = re.compile(r"(?<=[。！？!?])")


def strip_action(t: str) -> str:
    t = ACTION.sub("", t or "")
    t = re.sub(r"[ \t]+", " ", t)
    return "\n".join(x.strip() for x in t.splitlines() if x.strip())


def shape_info(t: str, max_bubbles: int = 3):
    """和 shape 一样整形，另外告知有没有被截断——截断必须能被看见，不能静默。"""
    text = shape(t, max_bubbles)
    dense = lambda s: len("".join((s or "").split()))
    return text, dense(strip_action(t)) > dense(text)


def shape(t: str, max_bubbles: int = 3) -> str:
    t = strip_ai_preface(strip_action(t))
    if not t:
        return ""
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    # 一条里有两个以上问句，拆成短气泡
    if len(lines) == 1 and t.count("？") >= 2 and len(t) <= 80:
        lines = [x.strip() for x in SPLIT.split(t) if x.strip()]
    if len(lines) > max_bubbles:
        head = lines[:max_bubbles - 1]
        tail = "".join(lines[max_bubbles - 1:])
        lines = head + [tail]
    # 单条太长，按句号再拆一次；在气泡预算内尽量多留句子，不静默丢后半截
    out = []
    for x in lines:
        if len(x) > 55:
            parts = [p.strip() for p in SPLIT.split(x) if p.strip()]
            room = max(max_bubbles - len(out), 1)
            if len(parts) <= room:
                out += parts
            elif room > 1:
                out += parts[:room - 1] + ["".join(parts[room - 1:])]
            else:
                out.append("".join(parts))
        else:
            out.append(x)
    text = "\n".join(out[:max_bubbles])
    if len(text) > 180:
        cut = max(text.rfind(mark, 0, 160) for mark in "。！？!?")
        text = text[:cut + 1] if cut >= 0 else text[:157] + "…"
    return text
