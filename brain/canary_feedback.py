#!/usr/bin/env python3
"""把用户每天对聊天/V4 的自然反馈记进 data/canary/feedback.jsonl（只我/报告用）。"""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEEDBACK = ROOT / "data/canary/feedback.jsonl"


def add(note: str, date: str = "", tags: str = "") -> dict:
    rec = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "date": date or datetime.date.today().isoformat(),
           "note": note.strip(), "tags": [t.strip() for t in tags.split(",") if t.strip()]}
    FEEDBACK.parent.mkdir(parents=True, exist_ok=True)
    with FEEDBACK.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--note", required=True)
    ap.add_argument("--date", default="")
    ap.add_argument("--tags", default="")
    a = ap.parse_args(argv)
    print(json.dumps(add(a.note, a.date, a.tags), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
