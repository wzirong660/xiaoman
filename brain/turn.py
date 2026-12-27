"""大脑 turn v0：自报权重 → 判断 → 姿态 → 回复（A/B 同源）。

纯逻辑：拼提示词、解析/校验输出；不发请求、不写 DB。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from brain.weights import load_profile

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "turn_v0.md"
STANCE_MODES = ("plain", "soft", "short", "tease", "withdraw", "push", "ask", "withhold", "care", "own")
JUDGMENT_CHOICES = ("reply_own", "reply_short", "ask_back", "push_back", "withhold", "reply_repair", "reply_comfort")
STATE_KEYS = ("day_plan_day", "day_plan", "emotion", "energy", "agency", "relationship_stage", "her_action", "recent")


def load_prompt(path: str | Path | None = None) -> str:
    return Path(path or PROMPT_PATH).read_text(encoding="utf-8")


def _compact_profile(profile: dict) -> dict:
    keys = ("version", "omega", "value_order", "value_notes", "state_mod", "relation", "salience", "impulse", "confidence_rule")
    return {k: profile.get(k) for k in keys if k in profile}


def _state_view(state_snapshot: dict | None) -> dict:
    st = state_snapshot or {}
    out = {k: st.get(k) for k in STATE_KEYS if st.get(k) is not None}
    if "recent" in out and isinstance(out["recent"], list):
        out["recent"] = out["recent"][-8:]
    return out


def build_messages(O: dict, state_snapshot: dict | None, profile: dict | None = None,
                   task: str = "回他刚发的这句话。", context: list[dict] | None = None,
                   prompt_path: str | Path | None = None, memories: list[dict] | None = None) -> list[dict]:
    """O: {his, context?, raw?, experience?, state?, note?}；返回 [system, user]。"""
    prof = profile or load_profile()
    o = dict(O or {})
    if context is not None:
        o["context"] = context
    elif "context" not in o:
        o["context"] = (state_snapshot or {}).get("recent", [])
    life_block = ""
    if memories is not None:
        from brain.life_memory import memory_block
        life_block = "\n【她记得的旧事（回忆，不是档案；自然用，不硬提）】\n" + memory_block(memories) + "\n"
    user = "\n".join([
        "【原数据 O】",
        json.dumps(o, ensure_ascii=False, indent=1),
        "",
        "【真实状态】",
        json.dumps(_state_view(state_snapshot), ensure_ascii=False, indent=1),
        life_block,
        "【权重配置 W-v0.1】",
        json.dumps(_compact_profile(prof), ensure_ascii=False, indent=1),
        "",
        "【任务】",
        str(task or "回他刚发的这句话。"),
        "",
        "只输出一个 JSON 对象（含 weights_used/judgment/chosen_stance/reply/withhold），不要 markdown 代码块，不要解释。",
    ])
    return [{"role": "system", "content": load_prompt(prompt_path)}, {"role": "user", "content": user}]


def _num(v, default=0.0):
    try:
        return max(0.0, min(1.0, float(v)))
    except (TypeError, ValueError):
        return default


def parse_turn(raw: str) -> dict:
    """解析并校验大脑 turn 输出；observed 必须 true；withhold 与 reply 必须自洽。"""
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
    w = d.get("weights_used")
    if not isinstance(w, dict):
        raise ValueError("缺 weights_used")
    if w.get("observed") is not True:
        raise ValueError("weights_used.observed 必须是 true（大脑自报）")
    if not isinstance(w.get("salience"), list) or not w["salience"]:
        raise ValueError("weights_used.salience 必须是非空列表")
    if not isinstance(w.get("values_hit"), list):
        raise ValueError("weights_used.values_hit 必须是列表")
    if not isinstance(w.get("state_mod"), dict) or not w["state_mod"]:
        raise ValueError("weights_used.state_mod 必须是非空 dict")
    if not isinstance(w.get("omega_hit"), list):
        w["omega_hit"] = []
    w = dict(w)
    w["observed"] = True
    w["confidence"] = _num(w.get("confidence"))
    w.setdefault("value_conflict", "")
    w.setdefault("relation", "")
    w.setdefault("impulse", "")
    j = d.get("judgment")
    if not isinstance(j, dict):
        raise ValueError("缺 judgment")
    if j.get("choice") not in JUDGMENT_CHOICES:
        raise ValueError(f"judgment.choice 必须是 {JUDGMENT_CHOICES} 之一")
    if not str(j.get("why") or "").strip():
        raise ValueError("judgment 缺 why")
    j = dict(j)
    j["confidence"] = _num(j.get("confidence"), w["confidence"])
    cs = d.get("chosen_stance")
    if not isinstance(cs, dict):
        raise ValueError("缺 chosen_stance")
    if cs.get("mode") not in STANCE_MODES:
        raise ValueError(f"chosen_stance.mode 必须是 {STANCE_MODES} 之一")
    cs = {"mode": cs["mode"], "label": str(cs.get("label") or "")}
    withhold = bool(d.get("withhold", False))
    reply = str(d.get("reply") or "").strip()
    if withhold and reply:
        raise ValueError("withhold=true 时 reply 必须为空")
    if not withhold and not reply:
        raise ValueError("withhold=false 时 reply 不能为空")
    if withhold and cs["mode"] != "withhold":
        raise ValueError("withhold=true 时 chosen_stance.mode 应为 withhold")
    return {"weights_used": w, "judgment": j, "chosen_stance": cs, "reply": reply, "withhold": withhold}


def validate_observed_weights(w: dict) -> None:
    """A 记录用：只接受 observed=true 的自报权重。"""
    if not isinstance(w, dict) or w.get("observed") is not True:
        raise ValueError("weights_used 必须是大脑自报 observed=true")
    for k in ("salience", "values_hit", "state_mod"):
        if k not in w:
            raise ValueError(f"weights_used 缺 {k}")
