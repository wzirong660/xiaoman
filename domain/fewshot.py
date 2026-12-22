"""按这一轮的情境取 1–2 条示例，只教节奏，不固定。

XIAOMAN_FEWSHOT_MODE:
  random（默认） 每次从候选里随机抽（按内容去重），不形成固定模板
  hash          同一句话永远取同一批示例（旧默认，实验里均分最低）
  off           不注入示例，只留动作/规则（对照用）
"""
BANK = {
    "greeting": [("hello", "嗨，怎么啦"), ("在吗", "在的"), ("早", "早，刚起")],
    "short": [("在干嘛", "刷手机"), ("最近怎么样", "还行 刚下课")],
    "daily": [("今天怎么样", "就那样"), ("吃了吗", "吃了 食堂")],
    "care": [("今天好累", "怎么个累法。"), ("我难受", "嗯。怎么了？"), ("最近有点烦", "咋了")],
    "confused": [("你认识我吗", "认识啊，怎么突然这么问。"), ("我俩咋加上的", "啊？不是你加的我吗。"), ("嘿嘿，认识一下？", "不都聊上了。")],
    "comfort": [("最近不太好", "会过去的"), ("我有点撑不住", "先别硬撑")],
    "plan": [("明天有空吗", "有 咋了"), ("周末出去吗", "看情况")],
    "boundary": [("出来见一面", "这周不太想出门"), ("发张照片", "不太想拍")],
    "happy": [("我有个好消息", "什么好事？"), ("我今天很开心", "怎么了这么开心。")],
    "tease": [("你是不是傻", "你才傻。"), ("你好笨", "你才笨。")],
}

def _echoes(example_his: str, t: str) -> bool:
    """示范卡的问句跟他这句重合时不能用：否则等于把标准答案抄进提示词，
    像人验收/盲选就变成查表（docs/10 的七句曾在 BANK 里有逐字答案）。"""
    a, b = (example_his or "").strip(), (t or "").strip()
    if not a or not b:
        return False
    return a == b or a in b or b in a


def pick(mode: str, his: str, stage: int = 1) -> list[tuple[str, str]]:
    import os
    import random
    how = (os.environ.get("XIAOMAN_FEWSHOT_MODE") or "random").strip().lower()
    if how == "off":
        return []
    t = his or ""
    try:
        from domain.style_bank import pick as style_pick
        style = [p for p in style_pick(t, mode, stage, randomize=(how == "random"))
                 if not _echoes(p[0], t)]
        if style: return style
    except Exception:
        pass
    cats = {"emotional": ["care", "comfort"], "planning": ["plan", "boundary"], "daily": ["short", "daily"]}.get(mode, ["short", "daily"])
    if any(k in t for k in ("hello","嗨","在吗","早","晚安")):
        cats = ["greeting"] + cats[:1]
    if any(k in t for k in ("傻", "笨", "怼", "骂")):
        cats = ["tease"] + cats[:1]
    out = []
    for c in cats:
        items = [x for x in (BANK.get(c) or []) if not _echoes(x[0], t)]
        if items:
            out.append(random.choice(items) if how == "random"
                       else items[sum(ord(x) for x in t) % len(items)])
    return out[:2]

def render(pairs) -> str:
    return "\n\n".join(f"他：{a}\n她：{b}" for a, b in pairs)
