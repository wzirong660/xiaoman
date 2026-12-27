"""大脑 2.2 · decision v1：只出决定/姿态/表达意图，不说最终话。

- 输入：O + 真实状态 + 权重配置 + recall 的旧事
- 输出：weights_used / judgment / chosen_stance / speech_intent / withhold（**无 reply**）
- 嘴（speaker）再把它说成最终话；防“背简历/硬提旧事/每段年糕画画”由 speaker prompt + 评估卡。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from brain.datasets_v1 import compact_profile, compact_state
from brain.turn import JUDGMENT_CHOICES, STANCE_MODES
from brain.weights import load_profile

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "decision_v1.md"
SYS_DECISION = (
    "你是小满的大脑，不是嘴。只做决定：weights_used（observed=true，显著/价值/状态调制/冲突/冲动/置信）、"
    "judgment（choice/why/expected/identity_check）、chosen_stance（mode/label）、"
    "speech_intent（say/avoid/length）、withhold。**不要输出 reply/最终话**；不要输出 markdown；只输出 JSON。"
)
LENGTHS = ("short", "medium")


def _compact_memories(mems: list[dict] | None) -> list[dict]:
    out = []
    for m in (mems or [])[:2]:
        out.append({k: m.get(k) for k in ("id", "age", "year", "title", "scene", "event", "feeling", "meaning") if m.get(k) not in (None, "")})
    return out


def build_messages(O: dict, state: dict | None, profile: dict | None = None,
                   memories: list[dict] | None = None) -> list[dict]:
    prof = profile or load_profile()
    o = dict(O or {})
    o.pop("original_reply", None)      # P2-4：旧轨原句不进大脑（避免 OOD/锚定，只给嘴参考）
    if isinstance(o.get("context"), list):
        o["context"] = [{"role": x.get("role"), "content": str(x.get("content") or "")[:160]} for x in o["context"][-4:]]
    user = {"O": o, "state": compact_state(state), "weights_profile": compact_profile(prof),
            "life_memories": _compact_memories(memories)}
    return [{"role": "system", "content": SYS_DECISION}, {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]


def _num(v, default=0.0):
    try:
        return max(0.0, min(1.0, float(v)))
    except (TypeError, ValueError):
        return default


def parse_decision(raw: str) -> dict:
    """解析并校验决定输出；严格禁止 reply / 最终话。"""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("输出里没有 JSON 对象")
    try:
        d = json.loads(text[a:b + 1])
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 解析失败: {exc}") from exc
    if not isinstance(d, dict):
        raise ValueError("输出必须是 JSON 对象")
    if d.get("reply") not in (None, ""):
        raise ValueError("decision 不应输出 reply（最终话交给嘴）")
    w = d.get("weights_used")
    if not isinstance(w, dict):
        raise ValueError("缺 weights_used")
    if w.get("observed") is not True:
        raise ValueError("weights_used.observed 必须是 true")
    if not isinstance(w.get("salience"), list) or not w["salience"]:
        raise ValueError("weights_used.salience 必须非空")
    if not isinstance(w.get("values_hit"), list):
        raise ValueError("weights_used.values_hit 必须列表")
    if not isinstance(w.get("state_mod"), dict) or not w["state_mod"]:
        raise ValueError("weights_used.state_mod 必须非空 dict")
    w = dict(w); w["observed"] = True; w["confidence"] = _num(w.get("confidence"))
    w.setdefault("omega_hit", []); w.setdefault("value_conflict", ""); w.setdefault("relation", ""); w.setdefault("impulse", "")
    j = d.get("judgment")
    if not isinstance(j, dict):
        raise ValueError("缺 judgment")
    if j.get("choice") not in JUDGMENT_CHOICES:
        raise ValueError(f"judgment.choice 非法: {j.get('choice')}")
    if not str(j.get("why") or "").strip():
        raise ValueError("judgment 缺 why")
    j = dict(j); j["confidence"] = _num(j.get("confidence"), w["confidence"])
    j.setdefault("choice_label", ""); j.setdefault("expected", ""); j.setdefault("identity_check", "")
    cs = d.get("chosen_stance")
    if not isinstance(cs, dict) or cs.get("mode") not in STANCE_MODES:
        raise ValueError(f"chosen_stance 非法: {cs}")
    cs = {"mode": cs["mode"], "label": str(cs.get("label") or "")}
    si = d.get("speech_intent")
    if not isinstance(si, dict):
        raise ValueError("缺 speech_intent")
    length = si.get("length")
    if length not in LENGTHS:
        raise ValueError(f"speech_intent.length 非法: {length}")
    say = str(si.get("say") or "").strip()
    avoid = si.get("avoid")
    if not isinstance(avoid, list):
        raise ValueError("speech_intent.avoid 必须列表")
    avoid = [str(x).strip() for x in avoid if str(x).strip()][:5]
    withhold = bool(d.get("withhold", False))
    if withhold and say:
        raise ValueError("withhold=true 时 speech_intent.say 必须为空")
    if not withhold and not say:
        raise ValueError("withhold=false 时 speech_intent.say 不能为空")
    if withhold and cs["mode"] != "withhold":
        raise ValueError("withhold=true 时 chosen_stance.mode 应为 withhold")
    return {"weights_used": w, "judgment": j, "chosen_stance": cs,
            "speech_intent": {"say": say, "avoid": avoid, "length": length}, "withhold": withhold}


def salvage_decision(raw: str) -> dict | None:
    """从被截断/avoid 列表发疯的 raw 里抢救决策：抓 weights_used/judgment/chosen_stance，意图派生。

    不改判断/姿态；只用于模型输出尾部失控时的兜底；失败返回 None。
    """
    text = str(raw or "")
    decoder = json.JSONDecoder()

    def grab(key):
        i = text.find(f'"{key}"')
        if i < 0:
            return None
        j = text.find("{", i)
        if j < 0:
            return None
        try:
            obj, _ = decoder.raw_decode(text[j:])
            return obj
        except Exception:
            return None

    w = grab("weights_used")
    j = grab("judgment")
    cs = grab("chosen_stance")
    if not (isinstance(w, dict) and isinstance(j, dict) and isinstance(cs, dict)):
        return None
    w = dict(w)
    if not w.get("state_mod"):
        w["state_mod"] = {"effort": "低", "explain": "少"}
    w.setdefault("observed", True)
    w.setdefault("salience", ["他刚那句"])
    w.setdefault("values_hit", [])
    d = {"weights_used": w, "judgment": j, "chosen_stance": cs, "withhold": cs.get("mode") == "withhold"}
    d["speech_intent"] = derive_intent(d)
    try:
        return parse_decision(json.dumps(d, ensure_ascii=False))
    except Exception:
        return None


def validate_decision(d: dict) -> None:
    """对已解析决定再校验一次（供 b 数据/测试用）。"""
    parse_decision(json.dumps({k: d.get(k) for k in ("weights_used", "judgment", "chosen_stance", "speech_intent", "withhold")}, ensure_ascii=False))


# 已有 A 数据没有 speech_intent：从判断/姿态确定性派生；生成的 life 数据用 LLM 的 intent
SAY = {
    "reply_own": "说自己的，不顺着哄",
    "reply_short": "接住他这句，按状态短说",
    "ask_back": "先接住，再问清楚他具体怎么回事",
    "push_back": "把不认/不同意的点顶回去",
    "withhold": "",
    "reply_repair": "先把误会/关系说清楚，不绕",
    "reply_comfort": "接住他的情绪，不急着讲道理",
}


def derive_intent(row: dict) -> dict:
    j = row.get("judgment") or {}
    cs = row.get("chosen_stance") or {}
    choice = j.get("choice", "reply_short")
    mode = cs.get("mode", "short")
    w = row.get("weights_used") or {}
    withhold = bool(row.get("withhold", False))
    avoid = ["不编没给的事实", "不替人做决定", "不暴露权重/JSON"]
    if mode in ("short", "plain", "withdraw"):
        avoid.append("不展开长篇/不说教")
    if choice == "push_back" or mode == "push":
        avoid.append("不软成讨好")
    if choice == "ask_back" or mode == "ask":
        avoid.append("不空泛追问/不审问")
    if choice == "reply_comfort" or mode == "care":
        avoid.append("不客服腔/不说'我理解你的感受'")
    if withhold:
        avoid.append("不说违心话/不硬找话")
    if w.get("value_conflict"):
        avoid.append("不在冲突里替他做决定")
    say = "" if withhold else (SAY.get(choice) or "按判断说清要点")
    length = "short" if mode in ("short", "plain", "ask", "push", "withdraw", "care") else "medium"
    if withhold:
        length = "short"
    return {"say": say, "avoid": list(dict.fromkeys(avoid))[:5], "length": length}
