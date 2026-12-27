#!/usr/bin/env python3
"""大脑 2.2：decision 2.2（带回忆，无 reply）→ speaker v1（带回忆）→ 最终话。

用法：
  python brain/run_brain_v2.py --message "小学读什么书" --adapter data/brain/fullft_runs/qlora-2.2d-brain-80
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brain import decisions as dec  # noqa: E402
from brain import life_memory as lm  # noqa: E402
from brain import speaker  # noqa: E402
from brain.weights import load_profile  # noqa: E402

VERSION = (Path(__file__).resolve().parent / "VERSION").read_text(encoding="utf-8").strip()
DEFAULT_MODEL = str(Path.home() / "dafeiyu/models/Qwen3.5-9B-MLX-4bit")
DEFAULT_ADAPTER = "data/brain/fullft_runs/qlora-2.2d-brain-80"


def render(tok, messages: list[dict]) -> str:
    try:
        return tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=False, enable_thinking=False)
    except TypeError:
        return tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)


def load_brain(model_path: str | None = None, adapter_path: str | None = None):
    from mlx_lm import load
    mp = model_path or DEFAULT_MODEL
    ap = adapter_path if adapter_path is not None else str(ROOT / DEFAULT_ADAPTER)
    return load(mp, adapter_path=ap or None)


def generate_decision(model, tok, O: dict, state: dict, profile: dict | None = None,
                      memories: list[dict] | None = None, max_tokens: int = 800, temp: float = 0.55) -> tuple[dict | None, str]:
    from mlx_lm.generate import generate
    from mlx_lm.sample_utils import make_sampler
    prof = profile or load_profile()
    msgs = dec.build_messages(O, state, prof, memories)
    prompt = render(tok, msgs)
    raw = ""
    for attempt in range(4):
        raw = generate(model, tok, prompt, max_tokens=max_tokens + (200 if attempt else 0) + (100 if attempt > 1 else 0),
                       sampler=make_sampler(temp=temp if attempt == 0 else 0.35))
        try:
            return dec.parse_decision(raw), raw
        except Exception:
            continue
    # 兜底修复：只补缺失的 state_mod/relation/impulse 等非核心键，不改判断/姿态/意图；标记 repaired
    try:
        a, b = raw.find("{"), raw.rfind("}")
        d = json.loads(raw[a:b + 1])
        w = d.get("weights_used")
        if isinstance(w, dict) and not w.get("state_mod"):
            w["state_mod"] = {"effort": "低", "explain": "少"}
            raw2 = json.dumps(d, ensure_ascii=False)
            return dec.parse_decision(raw2), raw
    except Exception:
        pass
    try:
        salv = dec.salvage_decision(raw)
        if salv is not None:
            return salv, raw
    except Exception:
        pass
    return None, raw


def final_reply(model, tok, O: dict, state: dict, profile: dict | None = None,
                memories: list[dict] | None = None, max_tokens: int = 560) -> dict:
    """大脑决定 → 嘴最终话；返回 decision/memories/reply/raw。"""
    prof = profile or load_profile()
    his = str((O or {}).get("his", ""))
    mems = memories if memories is not None else lm.recall(his, k=2)
    decision, raw = generate_decision(model, tok, O, state, prof, mems, max_tokens=max_tokens)
    if decision is None:
        return {"ok": False, "decision": None, "raw": raw, "memories": mems, "reply": ""}
    reply = speaker.speak(his, (O or {}).get("context") or [], state, decision, prof, memories=mems,
                          original_reply=(O or {}).get("original_reply") or None)
    return {"ok": bool(reply), "decision": decision, "raw": "", "memories": mems, "reply": reply}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--message", required=True)
    ap.add_argument("--state-file", required=True)
    ap.add_argument("--adapter", default="")
    ap.add_argument("--no-memory", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "logs/brain"))
    a = ap.parse_args()
    state = json.loads(Path(a.state_file).read_text(encoding="utf-8"))
    model, tok = load_brain(None, a.adapter or None)
    mems = [] if a.no_memory else lm.recall(a.message, k=2)
    r = final_reply(model, tok, {"his": a.message, "context": []}, state, memories=mems)
    rec = {"brain_version": VERSION, "at": datetime.datetime.now().isoformat(timespec="seconds"),
           "message": a.message, "memory_ids": [m.get("id") for m in r["memories"]], **r}
    d = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"brain-v2-run-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": r["ok"], "brain_ok": r["decision"] is not None, "reply": r["reply"],
                      "stance": (r["decision"] or {}).get("chosen_stance"), "file": str(f)}, ensure_ascii=False))
    return 0 if r["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
