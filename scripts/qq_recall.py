#!/usr/bin/env python3
"""撤回小满 QQ 发过的开发/文件消息（只撤她自己发的；本地文件不删）。

用法：
    python scripts/qq_recall.py --last 1 --dry
    python scripts/qq_recall.py --last 2
    python scripts/qq_recall.py --all --dry
账本：~/dafeiyu/run/qq-sent-files.jsonl
"""
from __future__ import annotations
import argparse, json, urllib.request
from pathlib import Path

D = Path.home() / "dafeiyu"
LEDGER = D / "run" / "qq-sent-files.jsonl"


def _load() -> list[dict]:
    if not LEDGER.exists():
        return []
    return [json.loads(x) for x in LEDGER.read_text(encoding="utf-8").splitlines() if x.strip()]


def _call(action: str, payload: dict):
    tok = (D / "private" / "napcat-ws-token.txt").read_text(encoding="utf-8").strip()
    req = urllib.request.Request(f"http://127.0.0.1:3001/{action}", data=json.dumps(payload).encode(),
                                 method="POST", headers={"Content-Type": "application/json",
                                                          "Authorization": "Bearer " + tok})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--last", type=int, default=0)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--id", default="")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    rows = _load()
    if a.id:
        rows = [x for x in rows if str(x.get("message_id")) == a.id or x.get("name") == a.id]
    elif a.all:
        rows = rows
    elif a.last:
        rows = rows[-a.last:]
    else:
        print("要撤哪条？--last N / --id <message_id|文件名> / --all"); return 2
    if not rows:
        print("账本里没有匹配的发文件记录"); return 1
    for x in rows:
        mid = x.get("message_id")
        if a.dry:
            print(f"[dry] 撤回 {x.get('at')} {x.get('name')} message_id={mid}"); continue
        if not mid:
            print(f"跳过（无 message_id）：{x.get('name')}"); continue
        try:
            r = _call("delete_msg", {"message_id": mid})
            print(f"撤回 {x.get('name')}（{mid}）：{r.get('status')} {r.get('message') or ''}".strip())
        except Exception as e:
            print(f"撤回失败 {x.get('name')}（{mid}）：{type(e).__name__} {str(e)[:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
