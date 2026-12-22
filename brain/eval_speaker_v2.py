#!/usr/bin/env python3
"""边界候选对比：同一 2.2d 大脑决定，分别用 speaker v1/v2 说；只看新场景，不碰盲评/线上。

用法：python brain/eval_speaker_v2.py [--out data/rsi/boundary_eval.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brain import blind_v1 as bv  # noqa: E402
from brain import life_memory as lm  # noqa: E402
from brain import run_brain_v2 as rb  # noqa: E402
from brain import speaker as sp  # noqa: E402
from brain.weights import load_profile  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="data/rsi/boundary_eval.json"); a = ap.parse_args()
    try:
        os.environ.setdefault("XIAOMAN_API_TOKEN", (Path.home() / "dafeiyu/private/xiaoman-api-token.txt").read_text().strip())
    except Exception:
        pass
    scen = json.loads((ROOT / "data/rsi/boundary_scenarios.json").read_text(encoding="utf-8"))
    profile = load_profile(); model, tok = rb.load_brain(None, str(ROOT / "data/brain/fullft_runs/qlora-2.2d-brain-80"))
    out = []
    for i, sc in enumerate(scen):
        v = sc.get("variant", "base")
        if v not in bv.VARIANTS:
            v = bv.VARIANTS[i % len(bv.VARIANTS)]
        st = bv.variant_state(v)
        mems = lm.recall(sc["his"], k=2)
        dec, _ = rb.generate_decision(model, tok, {"his": sc["his"], "context": []}, st, profile, mems)
        if not dec:
            out.append({"id": sc["id"], "his": sc["his"], "error": "no_decision"}); continue
        replies = {}
        for ver in ("v1", "v2"):
            sp.PROMPT_PATH = ROOT / "brain/prompts" / f"speaker_{ver}.md"
            replies[ver] = sp.speak(sc["his"], [], st, dec, profile, memories=mems)
        out.append({"id": sc["id"], "his": sc["his"], "variant": sc["variant"], "domain": sc["domain"],
                    "stance": (dec.get("chosen_stance") or {}).get("label", ""), "reply_v1": replies["v1"], "reply_v2": replies["v2"]})
    p = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in out:
        print(f"{r['id']} {r['his']}\n  v1: {r.get('reply_v1', r.get('error'))}\n  v2: {r.get('reply_v2', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
