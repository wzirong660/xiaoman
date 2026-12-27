#!/usr/bin/env python3
"""每天保留聊天记录，并把他的话收成题库。

用法：
    python scripts/daily_chat.py                 # 导出昨天 + 重建题库
    python scripts/daily_chat.py --day 2026-12-14
    python scripts/daily_chat.py --all           # 回填所有有记录的日子
    python scripts/daily_chat.py --bank          # 只重建题库

输出：
    logs/daily-chat/YYYY-MM-DD.md     可读全文（标记他/她/时间）
    logs/daily-chat/YYYY-MM-DD.jsonl  原始行（role/at/content/request_id）
    logs/chat-bank/questions.jsonl    他的话题库（含是否问句/话题/她的回复）
    logs/chat-bank/questions.md       按天分组的可读题库
"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))

TOPIC_WORDS = (
    ("钱", ("钱", "工资", "房租", "穷", "富", "贵", "买", "花", "存", "赚", "开销", "生活费")),
    ("家庭", ("家", "爸妈", "父母", "妈", "爸", "亲戚", "回家", "宜昌")),
    ("未来", ("以后", "未来", "毕业", "工作", "考研", "上岸", "打算", "计划", "将来")),
    ("孤独", ("孤独", "一个人", "没人", "朋友", "室友", "舍友", "陪", "空")),
    ("画", ("画", "素描", "油画", "颜料", "画布", "老师", "作业", "改画", "画室")),
    ("关系", ("喜欢", "想", "爱", "见面", "关系", "对象", "谈恋爱", "在一起")),
    ("情绪", ("累", "烦", "难受", "开心", "高兴", "难受", "崩溃", "撑", "焦虑", "无聊", "委屈")),
)
QUESTION_RE = re.compile(r"[？?]|(吗|呢|怎么|为什么|为啥|什么|啥|哪|谁|几|多少|是不是|能不能|要不要|有没有)[？?]?$")


def _db() -> Path:
    return Path(os.environ.get("XIAOMAN_DB") or (R / "lore.db"))


def _session(session: str = "") -> str:
    if session:
        return session
    qq = (os.environ.get("QQ_OWNER") or "").strip()
    if not qq:
        try:
            qq = (Path.home() / "dafeiyu/private/owner-qq.txt").read_text(encoding="utf-8").strip()
        except OSError:
            qq = ""
    return f"qq_{qq}" if qq else "default"


def _dirs(out: str = ""):
    base = Path(out or os.environ.get("XIAOMAN_DAILY_CHAT_DIR") or (R / "logs" / "daily-chat"))
    bank = Path(os.environ.get("XIAOMAN_CHAT_BANK_DIR") or (R / "logs" / "chat-bank"))
    base.mkdir(parents=True, exist_ok=True)
    bank.mkdir(parents=True, exist_ok=True)
    return base, bank


def _day_bounds(day: str) -> tuple[float, float]:
    d = dt.date.fromisoformat(day)
    start = dt.datetime.combine(d, dt.time.min).timestamp()
    end = dt.datetime.combine(d + dt.timedelta(days=1), dt.time.min).timestamp()
    return start, end


def fetch_rows(day: str, session: str) -> list[dict]:
    """messages + message_archive 合并；归档旧消息也不丢。"""
    start, end = _day_bounds(day)
    db = _db()
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        cols = "id, role, content, at, request_id, meta"
        rows = []
        for table in ("messages", "message_archive"):
            try:
                q = (f"SELECT {cols} FROM {table} WHERE session_id=? AND at>=? AND at<? "
                     "ORDER BY at, id")
                for r in con.execute(q, (session, start, end)).fetchall():
                    rows.append({"id": r[0], "role": r[1], "content": r[2] or "",
                                 "at": float(r[3] or 0), "request_id": r[4] or "",
                                 "meta": r[5] or "", "source": table})
            except sqlite3.Error:
                continue
    finally:
        con.close()
    rows.sort(key=lambda x: (x["at"], x["id"]))
    seen = set(); out = []
    for r in rows:
        key = (r["role"], round(r["at"], 3), r["content"])
        if key in seen:
            continue
        seen.add(key); out.append(r)
    return out


def _fmt(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def export_day(day: str, session: str, out: str = "", rows: list[dict] | None = None) -> dict:
    base, _ = _dirs(out)
    rows = fetch_rows(day, session) if rows is None else rows
    md = [f"# 聊天记录 · {day}", "", f"消息 {len(rows)} 条（他 {sum(1 for r in rows if r['role']=='user')} / "
          f"她 {sum(1 for r in rows if r['role']=='assistant')}）", ""]
    for r in rows:
        who = "他" if r["role"] == "user" else "她"
        md.append(f"**{_fmt(r['at'])} · {who}**  ")
        md.append(r["content"].replace("\n", " / "))
        md.append("")
    (base / f"{day}.md").write_text("\n".join(md).rstrip() + "\n", encoding="utf-8")
    with (base / f"{day}.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps({"at": dt.datetime.fromtimestamp(r["at"]).isoformat(timespec="seconds"),
                                "role": r["role"], "content": r["content"],
                                "request_id": r.get("request_id", ""), "source": r.get("source", "")},
                               ensure_ascii=False) + "\n")
    return {"day": day, "messages": len(rows), "dir": str(base)}


def _topic(text: str) -> str:
    for name, words in TOPIC_WORDS:
        if any(w in (text or "") for w in words):
            return name
    return "日常"


def _all_rows(session: str) -> list[dict]:
    db = _db()
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = []
        for table in ("messages", "message_archive"):
            try:
                for r in con.execute(f"SELECT id,role,content,at,request_id FROM {table} "
                                     "WHERE session_id=? ORDER BY at,id", (session,)).fetchall():
                    rows.append({"id": r[0], "role": r[1], "content": r[2] or "",
                                 "at": float(r[3] or 0), "request_id": r[4] or "", "table": table})
            except sqlite3.Error:
                continue
    finally:
        con.close()
    rows.sort(key=lambda x: (x["at"], x["id"]))
    return rows


def build_bank(session: str) -> dict:
    """从他的话里收题库；每条他说的都保留，问句另标出来。"""
    _, bank = _dirs()
    rows = _all_rows(session)
    by_req = {}
    for r in rows:
        if r["role"] == "assistant" and r["request_id"] and r["request_id"] not in by_req:
            by_req[r["request_id"]] = r["content"]
    # fallback: 同一天里紧随其后的她的话
    for i, r in enumerate(rows):
        if r["role"] != "user" or r["request_id"] in by_req:
            continue
        for nxt in rows[i + 1:i + 3]:
            if nxt["role"] == "assistant" and 0 <= nxt["at"] - r["at"] < 300:
                by_req[r["request_id"] or f"near-{i}"] = nxt["content"]
                r["request_id"] = r["request_id"] or f"near-{i}"
                break
    records = []
    seen = set()
    for r in rows:
        if r["role"] != "user":
            continue
        text = (r["content"] or "").strip()
        if not text:
            continue
        key = (round(r["at"], 3), text)
        if key in seen:
            continue
        seen.add(key)
        when = dt.datetime.fromtimestamp(r["at"])
        records.append({
            "date": when.date().isoformat(), "at": when.isoformat(timespec="seconds"),
            "text": text, "is_question": bool(QUESTION_RE.search(text)),
            "topic": _topic(text), "reply": by_req.get(r["request_id"], ""),
            "request_id": r["request_id"],
        })
    with (bank / "questions.jsonl").open("w", encoding="utf-8") as f:
        for x in records:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    # 可读版：按天分组，只列他的话 + 她怎么接
    md = ["# 他的话题库（按天）", "", f"共 {len(records)} 条；问句 {sum(1 for x in records if x['is_question'])} 条。", ""]
    cur = ""
    for x in records:
        if x["date"] != cur:
            cur = x["date"]; md += [f"## {cur}", ""]
        mark = "Q" if x["is_question"] else "·"
        md.append(f"- {mark} [{x['topic']}] {x['text'].replace(chr(10), ' / ')}")
        if x["reply"]:
            md.append(f"  - 她：{x['reply'].replace(chr(10), ' / ')[:160]}")
    (bank / "questions.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"total": len(records), "questions": sum(1 for x in records if x["is_question"]),
            "bank": str(bank / "questions.jsonl")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--bank", action="store_true")
    ap.add_argument("--session", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    sid = _session(a.session)
    if a.bank:
        print(json.dumps(build_bank(sid), ensure_ascii=False)); return 0
    if a.all:
        rows = _all_rows(sid)
        days = sorted({dt.datetime.fromtimestamp(r["at"]).date().isoformat() for r in rows})
        out = []
        for d in days:
            out.append(export_day(d, sid, a.out))
        print(json.dumps({"days": len(days), "messages": sum(x["messages"] for x in out),
                          "bank": build_bank(sid)}, ensure_ascii=False))
        return 0
    day = a.day or (dt.date.today() - dt.timedelta(days=1)).isoformat()
    res = export_day(day, sid, a.out)
    res["bank"] = build_bank(sid)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
