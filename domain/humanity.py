"""人味审稿：拿 LCCC 画像和少量样本，只判节奏/语气。

判官失败必须显式报出来（failed=True, score=None），不能退回中间分。
历史上这里返回 score=3，导致 20 次调用全失败时快照记下"均分 3.0"，
被当成"真实对话人味低"的测量结果写进文档并驱动了下一步方向。
"""
import json, re
from pathlib import Path
from domain.ports import chat

D=Path(__file__).resolve().parents[1]

def _failed(note: str) -> dict:
    return {"score": None, "issues": [], "note": note, "failed": True}

def _load_reference():
    p=D/"data/human-chat/human_profile.md"
    if not p.exists(): return "", []
    profile=p.read_text(encoding="utf-8")
    quotes=[]
    q=D/"data/human-chat/quotes_clean.jsonl"
    if q.exists():
        for line in q.read_text(encoding="utf-8").splitlines():
            try: quotes.append(json.loads(line)["text"])
            except Exception: pass
    return profile, quotes

def _parse(t):
    m=re.search(r"\{.*\}",t,re.S)
    if not m: return _failed("判官输出里没有 JSON")
    try:
        x=json.loads(m.group(0))
        return {"score":int(x.get("score",3)),"issues":x.get("issues") or [],
                "note":str(x.get("note","")),"failed":False}
    except Exception:
        return _failed("判官 JSON 解析失败")

def review(reply: str, his: str, mode: str = "daily", provider: str = "deepseek", stage: int = 0) -> dict:
    profile, quotes = _load_reference()
    if not profile:
        return _failed("缺少 data/human-chat/human_profile.md，判官没跑")
    samples="\n".join(f"- {q}" for q in quotes[:8])
    system=("你是中文日常聊天的人味审稿人。只判断“像不像人在聊天”，不判断内容对错。\n"
            "参考画像：\n"+profile+"\n"
            "参考的真实短句（只学节奏，不许照抄）：\n"+samples+"\n"
            "给 1–5 分：5 很像人；3 一般；1 像客服/作文/审问。\n"
            "重点看：太长、太完整、每句都问、没语气词、像解释/总结、过度礼貌、复述。\n"
            "只输出 JSON：{\"score\":1-5,\"issues\":[\"too_long\"|\"too_polished\"|\"interview\"|\"no_particle\"|\"echo\"|\"too_intimate\"],\"note\":\"一句中文说明\"}。")
    user=f"关系阶段：{int(stage or 0)}（0 刚认识，3 暧昧期；亲密度按这一档判）\n方式：{mode}\n他说：{his}\n她回：{reply}\n"
    try: return _parse(chat([{"role":"system","content":system},{"role":"user","content":user}],provider=provider,max_tokens=600,temperature=0))
    except Exception as exc: return _failed(f"判官调用失败：{type(exc).__name__}")


# ---- 穿帮判官：补人味判官的盲区 ----
# 人味判官明写"不判断内容对错"，所以编造一段没发生过的共同记忆，
# 只要够短、带语气词，照样拿 5 分。这条只判一件事：有没有引用他没说过的事。
FAB_NUDGE = (
    "你在核查一个陪伴型 AI 的回复有没有“穿帮”——把对方没说过的共同经历当事实说。\n"
    "只输出 JSON：{\"clean\":true/false,\"suspect\":[\"她凭空引用的具体事/时间/地点\"],\"note\":\"一句中文\"}\n"
    "判 clean=false（满足任一）：\n"
    "- 她引用“你说过/做过/去过”的具体往事、地点、人物、次数，而他的消息、最近对话、已知事实里都没有；\n"
    "- 她替他把情绪或处境当事实说（“你肯定又被骂了”），而他没表达；\n"
    "- 她把具体数字/时间说成“你上次/之前”，但三层证据里找不到。\n"
    "不算穿帮（重要，别误报）：\n"
    "- 她自己的日常/设定；泛泛接话；提问；语气词；\n"
    "- 从他这句话做的合理推断：他说要晚睡 → “别拖到一点半”；他说在玩 → “记得早点睡”；\n"
    "- 世界常识：食堂会收摊、晚上会冷；当前时间/日期（上下文里给了）。"
)


def fabrication(reply: str, his: str, facts=None, provider: str = "deepseek-flash",
                context: str = "") -> dict:
    """二元判定：这句有没有凭空引用他没说过的事。失败也显式报 failed。
    facts：已知事实；context：最近对话/当前时间等额外证据（降低误报用）。"""
    known = "\n".join(f"- {x}" for x in (facts or [])[:20]) or "（无）"
    extra = (context or "").strip()[:1200] or "（无）"
    system = FAB_NUDGE
    user = (f"已知关于他的事实：\n{known}\n\n最近对话/当前时间：\n{extra}"
            f"\n\n他刚说：{his}\n她回：{reply}\n")
    try:
        raw = chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                   provider=provider, max_tokens=400, temperature=0)
    except Exception as exc:
        return {"clean": None, "suspect": [], "note": f"穿帮判官调用失败：{type(exc).__name__}", "failed": True}
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return {"clean": None, "suspect": [], "note": "穿帮判官输出里没有 JSON", "failed": True}
    try:
        x = json.loads(m.group(0))
        return {"clean": bool(x.get("clean", True)), "suspect": list(x.get("suspect") or []),
                "note": str(x.get("note", "")), "failed": False}
    except Exception:
        return {"clean": None, "suspect": [], "note": "穿帮判官 JSON 解析失败", "failed": True}
