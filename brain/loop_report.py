#!/usr/bin/env python3
"""链路闭环看板（L0 对账 + L1 shadow）：读 logs/loop，打印/写最新小结；只读。"""
from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from application import loop  # noqa: E402


def render(day: str | None = None) -> dict:
    ev = loop.read_events(day); ct = loop.read_controls(day); s = loop.summary(day)
    turns = [{"at": e.get("at"), "track": e.get("track"), "his": (e.get("his") or "")[:60],
              "sent_output": (e.get("sent_output") or "")[:80],
              "v3": (e.get("v3_reply") or "")[:60], "v4": (e.get("v4_reply") or "")[:60],
              "reconciled": e.get("reconciled")} for e in ev[-10:]]
    ctrls = [{"at": c.get("at"), "applied": c.get("applied"), "control": (c.get("result") or {}).get("control"),
              "error": c.get("error", ""), "input": {k: (c.get("input") or {}).get(k) for k in ("his", "sent_output")}}
             for c in ct[-10:]]
    return {"day": day or datetime.date.today().isoformat(), "summary": s, "turns": turns, "controls": ctrls}


def markdown(r: dict) -> str:
    s = r["summary"]; lines = [f"# 链路闭环看板 {r['day']}", "",
        f"- 轮次：{s['turns']}（V3/V4：{s['tracks']}）；V4 对账：{s['v4_reconciled']}",
        f"- shadow control：{s['shadow_controls']}（成功 {s['controls_ok']}）；**applied：{s['applied']}**（L1 只算不应用）",
        f"- control 均值：{s.get('control_means') or '（暂无）'}", ""]
    if r["turns"]:
        lines += ["## 最近轮次（L0 对账）", ""]
        for t in r["turns"]:
            rec = t.get("reconciled") or {}
            lines += [f"- {t['at']} [{t['track']}] 他：{t['his']}", f"  - 发出：{t['sent_output']}",
                      f"  - V3：{t['v3']}" + (f" / V4：{t['v4']}" if t.get("v4") else ""),
                      f"  - 对账：{rec if rec.get('track') != 'v3' else '无 canary 替换'}", ""]
    if r["controls"]:
        lines += ["## 最近 shadow control（未应用）", ""]
        for c in r["controls"]:
            lines += [f"- {c['at']} applied={c['applied']} 控制={c['control']}；输入：{c['input'].get('his')} → {c['input'].get('sent_output')}", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--day", default=""); ap.add_argument("--out", default=""); a = ap.parse_args(argv)
    r = render(a.day or None)
    if a.out:
        p = Path(a.out); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(markdown(r), encoding="utf-8")
    else:
        print(markdown(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
