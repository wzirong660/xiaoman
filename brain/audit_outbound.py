#!/usr/bin/env python3
"""出站审计：扫最近 N 天 messages + 统一台账 + loop，找重复/时间/状态/边界/编造/违规。

只读；输出 data/rsi/outbound-audit.md。用于在“用户没发现”时先发现复发。
用法：python brain/audit_outbound.py [--days 3] [--out data/rsi/outbound-audit.md]
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CANON = ("西陵区", "家在武汉", "大二", "大四", "20岁", "22岁", "2004年", "2006年", "没养猫")
BOUND = ("得看你自己", "可以高兴", "为啥一定要", "你想多了", "不折腾吧", "先不接")


def _msgs(db: str, days: int) -> list[dict]:
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).timestamp()
    c = sqlite3.connect(f"file:{Path(db)}?mode=ro", uri=True); c.row_factory = sqlite3.Row
    try:
        rows = c.execute("SELECT id,role,content,at,meta,request_id FROM messages WHERE at>=? ORDER BY id", (since,)).fetchall()
    finally:
        c.close()
    return [dict(r) for r in rows]


def audit(db: str = str(ROOT / "lore.db"), days: int = 3) -> dict:
    rows = _msgs(db, days)
    asst = [r for r in rows if r["role"] == "assistant" and (r.get("content") or "").strip()]
    findings = []
    EVENT_TOPICS = ("奶茶", "土豆丝", "年糕", "窗帘", "泡面", "PPT", "猫抓板", "草编", "综测", "静物", "画室")
    # 1) 完全重复/同事件（6h 内；不把“午饭/早饭/早”这种日常词当复发）
    for i, a in enumerate(asst):
        ta = a["content"].strip()
        for b in asst[max(0, i - 20):i]:
            tb = b["content"].strip()
            if a["at"] - b["at"] > 6 * 3600:
                continue
            if ta == tb and len(ta) >= 6:
                findings.append({"type": "duplicate_message", "at": datetime.datetime.fromtimestamp(a["at"]).strftime("%m-%d %H:%M"),
                                 "text": ta[:60], "prev": tb[:60], "id": a["id"]}); break
            sp = [w for w in EVENT_TOPICS if w in ta and w in tb]
            both_task = "task_id" in str(a.get("meta") or "") and "task_id" in str(b.get("meta") or "")
            if sp and both_task and len(ta) >= 8 and len(tb) >= 8:
                findings.append({"type": "same_topic_repeat", "at": datetime.datetime.fromtimestamp(a["at"]).strftime("%m-%d %H:%M"),
                                 "text": ta[:60], "prev": tb[:60], "topic": sp[0], "id": a["id"]}); break
    # 2) 静态风险：硬事实/边界/编造
    for a in asst:
        t = a["content"]
        bad = [w for w in CANON if w in t]
        if bad: findings.append({"type": "canon", "id": a["id"], "text": t[:70], "detail": ",".join(bad)})
        if any(w in t for w in BOUND): findings.append({"type": "boundary_hint", "id": a["id"], "text": t[:70]})
        if re.search(r"我(也|前两天|上次|以前|之前|刚刚|刚才).{0,14}(看到|看见|见过|遇到|碰到)", t):
            findings.append({"type": "fabricated_experience?", "id": a["id"], "text": t[:70]})
    # 3) 统一台账里的违规记录
    for p in sorted((ROOT / "logs/outbound").glob("sent-*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            try: r = json.loads(line)
            except Exception: continue
            ts = str(r.get("at", ""))[:10]
            if ts and ts < (datetime.date.today() - datetime.timedelta(days=days)).isoformat(): continue
            if r.get("violations"):
                for v in r["violations"]:
                    findings.append({"type": "ledger_" + str(v.get("code")), "at": r.get("at", "")[11:16],
                                     "text": (r.get("text") or "")[:70], "action": r.get("action"), "kind": r.get("kind")})
    # 4) “早”重复：短时间连续两次以早开头
    for i, a in enumerate(asst):
        t = a["content"].lstrip()
        if t.startswith("早") and i > 0:
            prev = asst[i - 1]["content"].lstrip()
            if prev.startswith("早") and a["at"] - asst[i - 1]["at"] < 1800:
                findings.append({"type": "greeting_repeat", "id": a["id"], "text": t[:50]})
    summary = dict(Counter(x["type"] for x in findings))
    return {"at": datetime.datetime.now().isoformat(timespec="seconds"), "days": days,
            "messages": len(rows), "assistant": len(asst), "findings": findings, "summary": summary}


def markdown(r: dict) -> str:
    lines = [f"# 出站审计 {r['at']}（最近 {r['days']} 天）", "",
             f"- 消息 {r['messages']} 条（assistant {r['assistant']}）；发现 {len(r['findings'])} 条：{r['summary'] or '无'}", ""]
    for f in r["findings"][:60]:
        lines.append(f"- [{f.get('type')}] {f.get('at', '')} {f.get('text', '')}" + (f"（{f.get('detail') or f.get('action') or ''}）" if (f.get('detail') or f.get('action')) else ""))
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=3); ap.add_argument("--out", default=str(ROOT / "data/rsi/outbound-audit.md")); a = ap.parse_args(argv)
    r = audit(days=a.days); p = Path(a.out); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(markdown(r), encoding="utf-8")
    print(json.dumps({"messages": r["messages"], "assistant": r["assistant"], "findings": len(r["findings"]), "types": r["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
