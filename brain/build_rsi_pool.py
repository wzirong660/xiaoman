#!/usr/bin/env python3
"""RSI 真实数据池（只读 DB/日志，不发送、不改记忆）。

- V3 主训练池：真实对话里由 V3 产生、且未被 canary 替换的轮（用户+assistant）；按 request_id 哈希切 80/20 train/holdout；
- V4 canary：整轮排除出训练，仅作评估/归因（V3 旧回复来自 canary log；V4 来自 DB 正文）；exclude_from_sft=true；
- V4 输出永不直接进 V3 训练池；后续要用于训练须人工/评估筛选后另建数据集。
用法：python brain/build_rsi_pool.py [--db lore.db] [--session qq_xxx] [--out data/rsi/pool]
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))
from brain import canary_report as cr  # noqa: E402


def owner_session(explicit: str = "") -> str:
    if explicit:
        return explicit
    try:
        q = (Path.home() / "dafeiyu/private/owner-qq.txt").read_text(encoding="utf-8").strip()
        return f"qq_{q}" if q else "default"
    except OSError:
        return "default"


def load_pairs(db: str | Path, session: str) -> list[dict]:
    c = sqlite3.connect(f"file:{Path(db)}?mode=ro", uri=True); c.row_factory = sqlite3.Row
    try:
        rows = c.execute("SELECT session_id,role,content,at,meta,request_id FROM messages WHERE request_id<>'' AND session_id=? ORDER BY id",
                         (session,)).fetchall()
    finally:
        c.close()
    by = {}
    for r in rows:
        d = by.setdefault(r["request_id"], {"request_id": r["request_id"], "session": session, "user": "", "assistant": "",
                                             "assistant_meta": "", "at": r["at"]})
        if r["role"] == "user":
            d["user"] = r["content"] or ""
        elif r["role"] == "assistant":
            d["assistant"] = r["content"] or ""; d["assistant_meta"] = r["meta"] or ""
    return list(by.values())


def _split(rid: str) -> str:
    return "holdout" if int(hashlib.sha256(rid.encode()).hexdigest()[:8], 16) % 5 == 0 else "train"


def _day(at) -> str:
    try:
        return datetime.datetime.fromtimestamp(float(at)).date().isoformat()
    except Exception:
        return str(at)[:10]


def build(db: str | Path, session: str, log_dir: str | Path | None = None) -> dict:
    pairs = load_pairs(db, session)
    events = cr.load_events(Path(log_dir) if log_dir else (ROOT / "logs/canary"))
    sent = {(e.get("session_id", ""), e.get("request_id", "")): e for e in events if e.get("sent")}
    v3, v4 = [], []
    for p in pairs:
        rid = p["request_id"]
        canary = "v4_canary" in p["assistant_meta"] or (p["session"], rid) in sent
        if canary:
            e = sent.get((p["session"], rid), {})
            old = str(e.get("v3_reply", ""))
            v4.append({"type": "canary_eval", "at": p["at"], "session": p["session"], "request_id": rid,
                       "user": p["user"], "v3": old, "v4": p["assistant"], "source": "v4_canary",
                       "exclude_from_sft": True, "eval_only": True,
                       "flags": cr.screen_flags(p["assistant"]),
                       "v3_v4_consistent": bool(old) and p["assistant"].strip() != old.strip()})
            continue
        if not p["user"] or not p["assistant"]:
            continue
        v3.append({"type": "sft", "at": p["at"], "session": p["session"], "request_id": rid,
                   "user": p["user"], "assistant": p["assistant"], "source": "v3_real",
                   "origin": "v3", "exclude_from_sft": False, "split": _split(rid)})
    train = [x for x in v3 if x["split"] == "train"]; hold = [x for x in v3 if x["split"] == "holdout"]
    stats = {"built_at": datetime.datetime.now().isoformat(timespec="seconds"), "session": session,
             "v3_total": len(v3), "v3_train": len(train), "v3_holdout": len(hold), "v4_canary_eval": len(v4),
             "v3_days": len({_day(x["at"]) for x in v3}), "v4_canary_days": len({_day(x["at"]) for x in v4}),
             "note": "V3 真实对话为主训练池；V4 canary 仅评估/归因，exclude_from_sft=true；不拿未筛选 V4 自训"}
    return {"train": train, "holdout": hold, "canary_eval": v4, "stats": stats}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "lore.db"))
    ap.add_argument("--session", default="")
    ap.add_argument("--out", default=str(ROOT / "data/rsi/pool"))
    a = ap.parse_args(argv)
    r = build(a.db, owner_session(a.session))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for name, key in (("v3_train.jsonl", "train"), ("v3_holdout.jsonl", "holdout"), ("v4_canary_eval.jsonl", "canary_eval")):
        with (out / name).open("w", encoding="utf-8") as f:
            for row in r[key]:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    (out / "stats.json").write_text(json.dumps(r["stats"], ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(r["stats"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
