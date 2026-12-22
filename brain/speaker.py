"""小满的“嘴”：最终输出模型。

大脑（turn_v0/QLoRA）只负责权重/判断/姿态/意图；这里把大脑决定变成最终说出口的话。
不暴露大脑、不输出 JSON/权重；withhold 时输出空串。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from brain.weights import load_profile

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "speaker_v1.md"
SYS_MOUTH = (
    "你是小满的最终表达模型（嘴），不是大脑。按大脑的决定/姿态/意图、她的状态和旧事，说出小满会说的话；"
    "1–2 句、短句有温度、像 QQ 聊天；不写小作文、不客服腔；不输出 JSON/权重/分析、不暴露大脑；不编事实、不替人决定；"
    "旧事只在相关时自然带一条，不背简历、不每句都提；不乱道谢、不空泛反问；不抢他的经历/不编自己做过的事；先看清他说的是谁/什么；大脑 withhold 时输出空。只输出最终话。"
)


def voice_core(profile: dict | None = None) -> list[str]:
    p = profile or load_profile()
    v = p.get("voice_core")
    if isinstance(v, list) and v:
        return v
    return ["句子短，有温度；不写小作文，不用客服腔/咨询腔。", "不替人做决定；不编事实。"]


def intent_from_brain(brain: dict | None) -> dict:
    """只取“决定/姿态/意图”，绝不把大脑的 reply/draft 原文交给嘴。"""
    b = brain or {}
    j = b.get("judgment") or {}
    if not j:
        # 兼容“已展平的决定/嘴输入”（choice/choice_label/why…），训练数据转换时用
        j = {k: b.get(k) for k in ("choice", "choice_label", "why", "expected", "identity_check", "confidence") if k in b}
    cs = b.get("chosen_stance") or {}
    w = b.get("weights_used") or {}
    return {
        "withhold": bool(b.get("withhold", False)),
        "choice": j.get("choice", ""),
        "choice_label": j.get("choice_label", ""),
        "why": j.get("why", ""),
        "expected": j.get("expected", ""),
        "identity_check": j.get("identity_check", ""),
        "chosen_stance": {"mode": cs.get("mode", ""), "label": cs.get("label", "")},
        "speech_intent": {"say": (b.get("speech_intent") or {}).get("say", ""),
                          "avoid": (b.get("speech_intent") or {}).get("avoid", []),
                          "length": (b.get("speech_intent") or {}).get("length", "")},
        "salience": w.get("salience", [])[:3],
        "value_conflict": w.get("value_conflict", ""),
        "impulse": w.get("impulse", ""),
        "confidence": j.get("confidence", w.get("confidence")),
    }


def build_messages(his: str, context: list[dict] | None, state: dict | None, brain: dict | None,
                   profile: dict | None = None, memories: list[dict] | None = None,
                   original_reply: str | None = None) -> list[dict]:
    prof = profile or load_profile()
    dec = intent_from_brain(brain)
    if memories is None:
        try:
            from brain import life_memory
            memories = life_memory.recall(his, k=2)
        except Exception:
            memories = []
    mem = [{"age": m.get("age"), "year": m.get("year"), "title": m.get("title"), "scene": m.get("scene"),
            "event": m.get("event"), "meaning": m.get("meaning")} for m in (memories or [])]
    try:
        from brain.life_memory import self_facts
        facts = self_facts()
    except Exception:
        facts = {}
    payload = {
        "his": his,
        "context": (context or [])[-6:],
        "original_reply": (original_reply or "").strip()[:300] or None,
        "real_state": state or {},
        "brain_decision": dec,
        "self_facts": facts,
        "life_memories": mem,
        "voice_core": voice_core(prof),
        "task": "按大脑的决定和姿态，说出小满此刻会对他说的话；只输出最终话，不要解释。",
    }
    return [{"role": "system", "content": PROMPT_PATH.read_text(encoding="utf-8")},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, indent=1)}]


def build_messages_compact(his: str, context: list[dict] | None, state: dict | None, brain: dict | None,
                           profile: dict | None = None, memories: list[dict] | None = None) -> list[dict]:
    """本地嘴训练/推理用 compact 输入：短 system + 精简状态/决定/旧事；与 mouth_compact 数据同分布。"""
    from brain.datasets_v1 import compact_state
    prof = profile or load_profile()
    dec = intent_from_brain(brain)
    if memories is None:
        try:
            from brain import life_memory
            memories = life_memory.recall(his, k=2)
        except Exception:
            memories = []
    mem = [{"age": m.get("age"), "title": m.get("title"), "scene": m.get("scene"), "event": m.get("event"),
            "meaning": m.get("meaning")} for m in (memories or [])]
    try:
        from brain.life_memory import self_facts
        facts = self_facts()
    except Exception:
        facts = {}
    payload = {
        "his": his,
        "context": (context or [])[-2:],
        "state": compact_state(state),
        "self_facts": facts,
        "brain": {"choice": dec["choice"], "choice_label": dec["choice_label"], "why": str(dec["why"])[:80],
                  "stance": dec["chosen_stance"], "intent": dec["speech_intent"], "withhold": dec["withhold"]},
        "memories": mem,
        "voice": voice_core(prof)[:3],
        "task": "按大脑决定说小满此刻会说的一句；只输出最终话。",
    }
    return [{"role": "system", "content": SYS_MOUTH}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]


def clean_reply(text: str) -> str:
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`").strip()
    # 去掉模型偶尔加的前缀/引号；不改变内容
    for pre in ("小满：", "小满:", "回复：", "回复:", "答：", "答:"):
        if t.startswith(pre):
            t = t[len(pre):].strip()
    if len(t) >= 2 and t[0] in "“\"「" and t[-1] in "”\"」":
        t = t[1:-1].strip()
    return t


def speak(his: str, context: list[dict] | None, state: dict | None, brain: dict | None,
          profile: dict | None = None, provider: str = "deepseek-pro", max_tokens: int = 260,
          temperature: float = 0.8, memories: list[dict] | None = None,
          original_reply: str | None = None) -> str:
    """调用最终输出模型；withhold 直接空串；空/报错重试一次；仍空返回空。"""
    dec = intent_from_brain(brain)
    if dec["withhold"]:
        return ""
    try:
        os.environ.setdefault("XIAOMAN_API_TOKEN", (Path.home() / "dafeiyu/private/xiaoman-api-token.txt").read_text().strip())
    except Exception:
        pass
    from infrastructure.llm import chat
    msgs = build_messages(his, context, state, brain, profile, memories=memories, original_reply=original_reply)
    last = ""
    for attempt in range(2):
        raw = chat(msgs, provider=provider, max_tokens=max_tokens, temperature=temperature if attempt == 0 else 0.5)
        reply = clean_reply(raw)
        if reply and not reply.lstrip().startswith("{"):
            return reply
        last = reply
    return last if last and not last.lstrip().startswith("{") else ""
