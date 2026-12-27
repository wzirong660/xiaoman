#!/usr/bin/env python3
"""通过小满 QQ 发文件，并记下 message_id，方便以后撤回。只有用户明确要求才用。

用法：python scripts/qq_send_file.py <file> [--name 显示名] [--dry]
账本：~/dafeiyu/run/qq-sent-files.jsonl（本地；不入 git）
"""
from __future__ import annotations
import argparse, datetime, json, urllib.request
from pathlib import Path

D = Path.home() / "dafeiyu"
LEDGER = D / "run" / "qq-sent-files.jsonl"


def _call(action: str, payload: dict, timeout: int = 90):
    tok = (D / "private" / "napcat-ws-token.txt").read_text(encoding="utf-8").strip()
    req = urllib.request.Request(f"http://127.0.0.1:3001/{action}", data=json.dumps(payload).encode(),
                                 method="POST", headers={"Content-Type": "application/json",
                                                          "Authorization": "Bearer " + tok})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--name", default="")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    p = Path(a.file).expanduser().resolve()
    if not p.is_file():
        print("❌ 文件不存在:", p); return 2
    owner = int((D / "private" / "owner-qq.txt").read_text(encoding="utf-8").strip())
    name = a.name or p.name
    if a.dry:
        print(f"[dry] 会发给 owner {owner}: {p} ({name})"); return 0
    r = _call("send_private_msg", {"user_id": owner,
                                   "message": [{"type": "file", "data": {"file": str(p), "name": name}}]})
    mid = (r.get("data") or {}).get("message_id") if isinstance(r.get("data"), dict) else None
    rec = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "message_id": mid,
           "user_id": owner, "file": str(p), "name": name, "status": r.get("status")}
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"发送：{r.get('status')} message_id={mid} → {name}")
    return 0 if r.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
