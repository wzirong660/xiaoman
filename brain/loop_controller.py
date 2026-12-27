#!/usr/bin/env python3
"""L1 shadow controller：2.2d 大脑读“他/上轮输出/上轮 control/状态”→ 3–5 个白名单旋钮。

只算不应用；不改 DB/不写状态/不发 QQ；输出经 normalize 夹回白名单。
用法：python brain/loop_controller.py --payload-file x.json [--adapter ...]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT = {"warmth": 0.5, "ask_budget": 1, "length": "normal", "share_level": 0.3,
           "rule_cards": [], "reason": "default", "confidence": 0.3}
CARDS = ("comfort_first", "no_judge", "no_repeat", "stage_distance", "concrete_care", "no_ask", "calm_low_energy")
PROMPT = Path(__file__).resolve().parent / "prompts" / "loop_control_v0.md"


def _f(v, lo, hi, default):
    try:
        x = float(v)
    except Exception:
        return default
    return max(lo, min(hi, x))


def normalize_control(obj: dict | None, reason_default: str = "invalid") -> dict:
    if not isinstance(obj, dict):
        return dict(DEFAULT, reason=reason_default)
    cards = obj.get("rule_cards") or []
    if not isinstance(cards, list):
        cards = []
    cards = [str(c) for c in cards if str(c) in CARDS][:3]
    length = obj.get("length") if obj.get("length") in ("short", "normal") else "normal"
    try:
        ask = int(obj.get("ask_budget", 1))
    except Exception:
        ask = 1
    return {"warmth": round(_f(obj.get("warmth"), 0.0, 1.0, 0.5), 2),
            "ask_budget": max(0, min(2, ask)),
            "length": length,
            "share_level": round(_f(obj.get("share_level"), 0.0, 1.0, 0.3), 2),
            "rule_cards": cards,
            "reason": str(obj.get("reason") or reason_default)[:40],
            "confidence": round(_f(obj.get("confidence"), 0.0, 1.0, 0.3), 2)}


def parse_control(raw: str) -> dict | None:
    t = (raw or "").strip()
    if t.startswith("```"):
        t = t.strip("`").strip()
        if t.lower().startswith("json"):
            t = t[4:].strip()
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return normalize_control(json.loads(t[a:b + 1]))
    except Exception:
        return None


def compact_state(state: dict | None) -> dict:
    st = state or {}
    def _j(x):
        if isinstance(x, str) and x.strip():
            try: return json.loads(x)
            except Exception: return {}
        return x if isinstance(x, dict) else {}
    en = _j(st.get("energy_state")) or _j(st.get("energy")); em = _j(st.get("emotion_state")) or _j(st.get("emotion"))
    dp = _j(st.get("day_plan")); ag = _j(st.get("agency_state")) or _j(st.get("agency"))
    out = {"relationship_stage": st.get("relationship_stage", 2),
           "energy": {"energy": en.get("energy"), "level": en.get("energy_level") or en.get("level"), "in_class": en.get("in_class")},
           "emotion": {"label": em.get("label"), "valence": em.get("valence")},
           "day_plan_day": st.get("day_plan_day", ""),
           "day_plan": {k: dp.get(k) for k in ("morning", "afternoon", "evening", "mood") if dp.get(k)},
           "agency": ag.get("label") or ag.get("chosen") or ""}
    return out


def build_messages(payload: dict) -> list[dict]:
    p = payload or {}
    user = {"他刚说的": p.get("his", ""),
            "你刚实际发出去的话（输出回脑）": p.get("sent_output") or p.get("last_output", ""),
            "再上一轮实际输出": p.get("last_output", ""),
            "再上一轮他说的": p.get("last_his", ""),
            "上轮影子 control（只参考，没应用）": p.get("last_control") or {},
            "她此刻的状态": compact_state(p.get("state")), "track": p.get("track", "v3")}
    return [{"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False, indent=1)}]


def generate_control(model, tok, payload: dict, max_tokens: int = 220) -> dict:
    """2.2d 生成 control；失败/解析不出 → 默认。不写任何东西。"""
    from mlx_lm.generate import generate
    from mlx_lm.sample_utils import make_sampler
    from brain import run_brain_v2 as rb
    msgs = build_messages(payload)
    raw = ""
    try:
        prompt = rb.render(tok, msgs)
        raw = generate(model, tok, prompt, max_tokens=max_tokens, sampler=make_sampler(temp=0.3))
        c = parse_control(raw)
        if c is not None:
            return {"ok": True, "control": c, "raw": raw}
    except Exception as e:  # noqa: BLE001
        raw = f"{type(e).__name__}: {e}"
    return {"ok": False, "control": normalize_control(None, "fallback"), "raw": (raw or "")[:800], "error": "parse_or_generate_failed"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--payload-file", required=True); a = ap.parse_args(argv)
    payload = json.loads(Path(a.payload_file).read_text(encoding="utf-8"))
    from brain import run_brain_v2 as rb
    model, tok = rb.load_brain(None, str(ROOT / "data/brain/fullft_runs/qlora-2.2d-brain-80"))
    print(json.dumps(generate_control(model, tok, payload), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
