#!/usr/bin/env python3
"""RSI L1 就绪度/缺口：聚合数据池、canary、反馈、夜间记忆，给出“现在能做什么/还差多少”。只读。"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _lines(p: Path) -> int:
    try:
        return sum(1 for x in p.read_text(encoding="utf-8").splitlines() if x.strip())
    except Exception:
        return 0


def collect() -> dict:
    pool = _json(ROOT / "data/rsi/pool/stats.json", {})
    rep = _json(ROOT / "data/canary/report-latest.json", {})
    fb = _lines(ROOT / "data/canary/feedback.jsonl")
    life = _json(ROOT / "data/life/history_v2.json", {})
    sent = int((rep.get("totals") or {}).get("sent", 0))
    v3 = int(pool.get("v3_total", 0)); hold = int(pool.get("v3_holdout", 0)); canary_eval = int(pool.get("v4_canary_eval", 0))
    flags = int((rep.get("screen") or {}).get("flagged", 0))
    # 下一版候选（2.2h/2.3）的启动门槛：真实 canary+反馈足够支撑边界/真实分布，且不污染现有数据
    ready = sent >= 20 or fb >= 10
    return {"at": datetime.datetime.now().isoformat(timespec="seconds"),
            "canary": {"sent": sent, "failed": int((rep.get("totals") or {}).get("failed", 0)), "flagged": flags,
                       "eval_rows": canary_eval},
            "feedback": fb, "v3_pool": {"total": v3, "holdout": hold, "train": int(pool.get("v3_train", 0)),
                                         "days": int(pool.get("v3_days", 0))},
            "life": {"version": life.get("version", ""), "memories": len(life.get("memories", []))},
            "next_candidate": {"ready": ready, "need_canary": max(0, 20 - sent) if fb < 10 else 0,
                               "need_feedback": max(0, 10 - fb) if sent < 20 else 0,
                               "rule": "canary>=20 或 feedback>=10 才启动下一版；V3+反馈为主，V4 canary 仅评估/归因；不拿未筛选 V4 自训"}}


def markdown(s: dict) -> str:
    c = s["canary"]; v = s["v3_pool"]; n = s["next_candidate"]
    return "\n".join([f"# RSI L1 状态 {s['at']}", "",
        f"- V4 canary：已发 {c['sent']} / 失败 {c['failed']} / 自动筛查 flagged {c['flagged']}；V4 eval 行 {c['eval_rows']}",
        f"- 用户反馈：{s['feedback']} 条",
        f"- V3 真实池：{v['total']} 轮（train {v['train']} / holdout {v['holdout']}，{v['days']} 天）",
        f"- 夜间记忆：{s['life']['version']} / {s['life']['memories']} 条",
        f"- 下一版候选：{'可启动' if n['ready'] else '未就绪'}（还差 canary {n['need_canary']} 条 / 反馈 {n['need_feedback']} 条；口径：{n['rule']}）", ""])


def main(argv=None) -> int:
    s = collect()
    out = ROOT / "data/rsi"; out.mkdir(parents=True, exist_ok=True)
    (out / "status.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "status.md").write_text(markdown(s), encoding="utf-8")
    print(json.dumps({"canary_sent": s["canary"]["sent"], "feedback": s["feedback"], "v3_train": s["v3_pool"]["train"],
                      "next_ready": s["next_candidate"]["ready"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
