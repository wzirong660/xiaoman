"""统一输出链：Inspect（Reality+Invariants）→ 记录/重写/回退 → 统一出站台账。

所有出口共用：V3 reply / canary / 非 direct / 主动 / bedtime / care / promise。
- 只读检查；不写 DB/状态；不改源码；不发送；
- 违规：reply/canary 可重写一次，仍违规回退；tasks 违规直接不发；
- 台账 logs/outbound/sent-YYYY-MM-DD.jsonl（私有，gitignore）。
"""
from __future__ import annotations

import datetime
import json
import os
from pathlib import Path

from application import invariants as inv
from application import reality as real

ROOT = Path(__file__).resolve().parents[1]


def _dir() -> Path:
    d = Path(os.environ.get("XIAOMAN_OUTBOUND_DIR") or (ROOT / "logs/outbound"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def ledger_path(day: str | None = None) -> Path:
    return _dir() / f"sent-{day or datetime.date.today().isoformat()}.jsonl"


def record(kind: str, text: str, his: str = "", session_id: str = "", request_id: str = "", track: str = "",
           violations: list[dict] | None = None, action: str = "ok", reality: dict | None = None) -> dict:
    rec = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "kind": kind, "session": session_id,
           "request_id": request_id, "track": track, "his": (his or "")[:300], "text": (text or "")[:500],
           "action": action, "violations": violations or [],
           "reality": {k: (reality or {}).get(k) for k in ("now", "period", "meal_hint", "activity", "day_plan_day")},
           "class": ((reality or {}).get("class") or {}).get("name", "")}
    try:
        with ledger_path().open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return rec


def inspect(text: str, his: str = "", context: list[dict] | None = None, session_id: str = "",
            kind: str = "reply", now=None, reality: dict | None = None):
    r = reality or real.snapshot(session_id, now=now, his=his, context=context)
    vs = inv.check(text, r, his=his, context=context, kind=kind)
    return r, vs


def codes(vs) -> str:
    return inv.summary(vs)


def review(text: str, his: str = "", context: list[dict] | None = None, session_id: str = "",
           kind: str = "reply", now=None, rewrite=None, fallback: str | None = None, log: bool = True):
    """检查 → 违规则 rewrite 一次 → 仍违规则 fallback（reply/canary）或空串（tasks）。返回 (text, violations, action)。"""
    r, vs = inspect(text, his, context, session_id, kind, now)
    blocks = inv.blocking(vs)
    if not blocks:
        if log:
            record(kind, text, his, session_id, "", "", vs, "ok", r)
        return text, vs, "ok"
    if rewrite is not None:
        try:
            again = rewrite(text, blocks)
        except Exception:
            again = ""
        if again and str(again).strip():
            r2, v2 = inspect(str(again), his, context, session_id, kind, now, reality=r)
            if not inv.blocking(v2):
                if log:
                    record(kind, str(again), his, session_id, "", "", vs, "rewritten", r)
                return str(again), vs, "rewritten"
    fb = "" if fallback is None else fallback
    action = "fallback" if fb else "suppressed"
    if log:
        record(kind, fb or text, his, session_id, "", "", vs, action, r)
    return fb, vs, action


def read(day: str | None = None) -> list[dict]:
    out = []
    try:
        for line in ledger_path(day).read_text(encoding="utf-8").splitlines():
            if line.strip():
                try: out.append(json.loads(line))
                except Exception: continue
    except Exception:
        pass
    return out
