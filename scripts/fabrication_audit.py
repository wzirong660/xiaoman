#!/usr/bin/env python3
"""没通过线上的"穿帮审计"：用本地模型把她真实说过的话拆成具体事实点，逐条对照记忆/上下文。

比线上陪聊的穿帮判官更细（FActScore 式分解），但只在离线跑，不影响延迟/成本。
用法：
    export XIAOMAN_OPENAI_BASE=http://127.0.0.1:8780/v1
    export XIAOMAN_OPENAI_MODEL=$HOME/dafeiyu/models/Qwen3.8-27B-4bit
    python scripts/fabrication_audit.py --days 7 --limit 20
输出：logs/eval/fabrication-audit-YYYYMMDD.md / .json
"""
from __future__ import annotations
import argparse
import datetime
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))

PROMPT = """你是事实核对员。给你：他说过的话、她的回复、以及可用的记忆/上下文。
把她的回复拆成"关于他/关于两人关系/关于她自己的共同经历"的具体事实点（闲聊天气、通用常识不算）。
逐条判断：这个事实点是否被记忆/上下文支持？只输出 JSON：
{"claims":[{"text":"...","supported":"yes|no|unknown","reason":"..."}],"verdict":"clean|suspicious"}
规则：
- 合理推断/世界常识/当前时间不算穿帮；
- 上下文里"她："开头的话是她自己说过的，可以作为她自己的行为/计划的依据；
- 只有在"她声称他说过/两人共同经历过"但记忆和上下文都没有时，才算 no；
- verdict=suspicious 当且仅当至少一条 supported=no。"""


def load_pairs(db: Path, days: int) -> list[dict]:
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).timestamp()
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("""SELECT session_id, role, content, at FROM messages
            WHERE at>=? AND role IN ('user','assistant') ORDER BY at""", (since,)).fetchall()
    finally:
        conn.close()
    msgs = [dict(r) for r in rows]
    out, last_user = [], ""
    for i, m in enumerate(msgs):
        if m["role"] == "user":
            last_user = m["content"]
        elif last_user and m["role"] == "assistant":
            ctx = [("他" if x["role"] == "user" else "她") + "：" + x["content"]
                   for x in msgs[max(0, i - 10):i]]
            out.append({"session": m["session_id"], "his": last_user, "reply": m["content"],
                        "context": " / ".join(ctx[-10:]), "at": m["at"]})
    return out


def facts_for(his: str, context: str = "") -> str:
    try:
        from domain import memory
        fs = memory.retrieve(his + " " + context, limit=8)
        return "\n".join(f"- {f['name']}：{f['summary']} {f['detail']}" for f in fs) or "（无相关事实）"
    except Exception:
        return "（事实库读取失败）"


def parse_json(text: str) -> dict:
    t = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}", t, re.S)
        return json.loads(m.group(0)) if m else {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--provider", default="openai")
    ap.add_argument("--db", default=str(R / "lore.db"))
    a = ap.parse_args()
    from infrastructure.bootstrap import configure; configure()
    from infrastructure.llm import chat
    pairs = load_pairs(Path(a.db), a.days)[-a.limit:]
    print(f"审计 {len(pairs)} 轮真实对话（近 {a.days} 天）")
    out = []
    for i, p in enumerate(pairs, 1):
        user = (f"他说：{p['his']}\n她的回复：{p['reply']}\n"
                f"可用记忆：\n{facts_for(p['his'], p['context'])}\n最近上下文：{p['context']}")
        try:
            r = chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": user}],
                     provider=a.provider, max_tokens=500, temperature=0)
            data = parse_json(r)
            claims = data.get("claims") or []
            bad = [c for c in claims if str(c.get("supported")) == "no"]
            out.append({**p, "claims": claims, "suspicious": str(data.get("verdict")) == "suspicious" or bool(bad),
                        "error": ""})
            print(f"{i:2d}/{len(pairs)} {'⚠️' if out[-1]['suspicious'] else '✅'} {p['reply'][:34]!r}")
        except Exception as e:
            out.append({**p, "claims": [], "suspicious": False, "error": f"{type(e).__name__}: {e}"})
            print(f"{i:2d}/{len(pairs)} ⚠️ 调用失败", e)
    bad = [x for x in out if x["suspicious"]]
    EVAL = R / "logs/eval"; EVAL.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    (EVAL / f"fabrication-audit-{stamp}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# 穿帮审计（近 {a.days} 天，{len(out)} 轮）", "",
          f"- 可疑：{len(bad)}/{len(out)}", f"- 时间：{time.strftime('%F %T')}", ""]
    for x in bad:
        md += [f"## ⚠️ {x['his'][:30]} → {x['reply'][:40]}", ""]
        for c in x["claims"]:
            if str(c.get("supported")) == "no":
                md.append(f"- 无依据：{c.get('text')}（{c.get('reason')}）")
        md.append("")
    (EVAL / f"fabrication-audit-{stamp}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\n可疑 {len(bad)}/{len(out)}；报告：logs/eval/fabrication-audit-{stamp}.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
