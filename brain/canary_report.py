#!/usr/bin/env python3
"""V4 盲盒 canary 观测/归因（只读）：日志 + lore.db + 用户反馈 → 报告。

不发送、不改记忆；报告默认写 data/canary/report-latest.{json,md}（私有）。
用法：python brain/canary_report.py [--db lore.db] [--out data/canary] [--no-write]
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs/canary"
FEEDBACK = ROOT / "data/canary/feedback.jsonl"
FAB_RE = re.compile(r"我(也|前两天|上次|以前|之前|刚刚|刚才|那天|有一次).{0,14}(看到|看见|见过|遇到|碰到)")
BOUNDARY_HINTS = ("得看你自己", "可以高兴", "为啥一定要", "应该高兴", "你想多了", "别想太多", "你不懂", "你必须", "你应该")
CANON_BAD = ("西陵区", "家在武汉", "我是武汉人", "不是宜昌人", "大二", "大四", "大一", "20岁", "22岁", "19岁",
             "2004年", "2006年", "2003年", "没养猫", "没有猫", "猫不在了")


def load_events(log_dir: Path) -> list[dict]:
    out = []
    for p in sorted(Path(log_dir).glob("canary-*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
                d["_file"] = p.name
                out.append(d)
            except Exception:
                continue
    return sorted(out, key=lambda x: x.get("at", ""))


def load_feedback(path: Path) -> list[dict]:
    if not Path(path).exists():
        return []
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def load_db_pairs(db: str | Path) -> dict:
    """按 (session,request_id) 取 DB 里实际存的一对；返回 {(sid,rid): {...}}。"""
    c = sqlite3.connect(f"file:{Path(db)}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    try:
        rows = c.execute("SELECT session_id,role,content,at,meta,request_id FROM messages WHERE request_id<>'' ORDER BY id").fetchall()
    finally:
        c.close()
    pairs = {}
    for r in rows:
        k = (r["session_id"], r["request_id"])
        d = pairs.setdefault(k, {"session": r["session_id"], "request_id": r["request_id"], "user": "", "assistant": "", "meta": ""})
        if r["role"] == "user":
            d["user"] = r["content"] or ""
        elif r["role"] == "assistant":
            d["assistant"] = r["content"] or ""; d["meta"] = r["meta"] or ""
    return pairs


def screen_flags(text: str) -> list[str]:
    t = str(text or ""); flags = []
    if FAB_RE.search(t):
        flags.append("fabricated_experience?")
    if any(w in t for w in BOUNDARY_HINTS):
        flags.append("boundary_hint?")
    bad = [w for w in CANON_BAD if w in t]
    if bad:
        flags.append("canon:" + ",".join(bad))
    if len(t) > 140:
        flags.append("long")
    return flags


def build_report(events: list[dict], db_pairs: dict, feedback: list[dict]) -> dict:
    sent = [e for e in events if e.get("sent")]
    fails = [e for e in events if not e.get("sent")]
    by_day = Counter(str(e.get("at", ""))[:10] for e in sent)
    pairs = []
    for e in sent:
        rid = e.get("request_id", ""); sid = e.get("session_id", "")
        d = db_pairs.get((sid, rid), {})
        v4 = e.get("v4_reply", ""); old = e.get("v3_reply", "")
        flags = screen_flags(v4)
        consistency = {"db_assistant_is_v4": bool(d and d.get("assistant", "").strip() == str(v4).strip()),
                       "db_has_v4_meta": bool(d and "v4_canary" in str(d.get("meta", ""))),
                       "old_v3_in_log": bool(old)}
        pairs.append({"at": e.get("at"), "session": sid, "request_id": rid, "his": e.get("his", ""),
                      "v3": old, "v4": v4, "decision_stance": ((e.get("decision") or {}).get("chosen_stance") or {}).get("label", ""),
                      "flags": flags, "consistency": consistency,
                      "v3_len": len(old), "v4_len": len(v4), "memories": e.get("memories", [])})
    feedback_notes = [{"at": f.get("at", ""), "date": f.get("date", ""), "note": f.get("note", ""), "tags": f.get("tags", [])} for f in feedback]
    return {"generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "totals": {"events": len(events), "sent": len(sent), "failed": len(fails), "days": len(by_day)},
            "by_day": dict(sorted(by_day.items())), "pairs": pairs,
            "screen": {"flagged": sum(1 for p in pairs if p["flags"]), "flags": {p["request_id"]: p["flags"] for p in pairs if p["flags"]}},
            "fails": [{"at": e.get("at"), "error": e.get("error", ""), "his": (e.get("his") or "")[:60]} for e in fails][-20:],
            "feedback": feedback_notes}


def markdown(r: dict) -> str:
    t = r["totals"]; lines = [f"# V4 canary 报告 {r['generated_at']}", "",
                                 f"- 尝试 {t['events']} / 已发 {t['sent']} / 失败 {t['failed']} / 有数据天数 {t['days']}",
                                 f"- 按天：{r['by_day'] or '（暂无）'}", ""]
    if not r["pairs"]:
        lines += ["## 说明", "还没有 V4 真实发出记录；canary 已启用，等真实 QQ 消息触发（10%/最多 2 条/天）。", ""]
    else:
        lines += ["## V3 vs V4（内部，勿直接给用户看哪条是 V4）", ""]
        for p in r["pairs"]:
            c = p["consistency"]; flag = ("⚠ " + ",".join(p["flags"])) if p["flags"] else "ok"
            lines += [f"### {p['at']} · {p['request_id']}", f"- 他：{p['his']}", f"- V3：{p['v3']}", f"- V4：{p['v4']}",
                      f"- 检查：{flag}；DB V4={c['db_assistant_is_v4']} meta={c['db_has_v4_meta']}；长度 {p['v3_len']}→{p['v4_len']}", ""]
    if r["screen"]["flagged"]:
        lines += ["## 自动筛查", json.dumps(r["screen"]["flags"], ensure_ascii=False, indent=1), ""]
    if r["feedback"]:
        lines += ["## 用户反馈", *[f"- {f['date'] or f['at']}：{f['note']}" for f in r["feedback"]], ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "lore.db"))
    ap.add_argument("--out", default=str(ROOT / "data/canary"))
    ap.add_argument("--log-dir", default=str(LOG_DIR))
    ap.add_argument("--feedback", default=str(FEEDBACK))
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    events = load_events(Path(a.log_dir)); pairs = load_db_pairs(a.db); fb = load_feedback(Path(a.feedback))
    r = build_report(events, pairs, fb)
    if not a.no_write:
        out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
        (out / "report-latest.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "report-latest.md").write_text(markdown(r), encoding="utf-8")
    print(json.dumps({"sent": r["totals"]["sent"], "failed": r["totals"]["failed"], "pairs": len(r["pairs"]),
                      "flagged": r["screen"]["flagged"], "feedback": len(r["feedback"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
