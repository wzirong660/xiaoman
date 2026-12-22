#!/usr/bin/env python3
"""轨道体检：她能不能稳定收发、记忆能不能稳定落盘。

检查：API/端口、DB 完整性/schema/WAL、归档库、待发任务、发件重试队列、备份新鲜度。
用法：python scripts/rail_doctor.py [--json]
"""
from __future__ import annotations
import argparse
import json
import socket
import sqlite3
import time
import urllib.request
from pathlib import Path

R = Path(__file__).resolve().parents[1]
H = Path.home()
TOKEN = ""
try:
    TOKEN = (H / "dafeiyu/private/xiaoman-api-token.txt").read_text(encoding="utf-8").strip()
except OSError:
    pass


def port_up(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def http_ok(url: str, token: bool = False) -> bool:
    try:
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + TOKEN} if token else {})
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def db_check(path: Path) -> dict:
    out = {"path": str(path), "exists": path.exists()}
    if not path.exists():
        return out
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        out["quick_check"] = c.execute("PRAGMA quick_check").fetchone()[0]
        out["user_version"] = c.execute("PRAGMA user_version").fetchone()[0]
        out["messages"] = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        out["pending_tasks"] = c.execute("SELECT COUNT(*) FROM tasks WHERE status='pending'").fetchone()[0]
        c.close()
    except Exception as e:
        out["error"] = type(e).__name__ + ": " + str(e)[:80]
    wal = path.with_name(path.name + "-wal")
    out["wal_kb"] = round(wal.stat().st_size / 1024) if wal.exists() else 0
    return out


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    checks = []
    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
    add("API 8787", port_up(8787) and http_ok("http://127.0.0.1:8787/api/health", token=True), "QQ API")
    add("Web 8788", port_up(8788), "测试 API（可选）")
    add("adapter 6199", port_up(6199), "QQ adapter WS")
    add("OneBot 3001", port_up(3001), "NapCat HTTP")
    db = db_check(R / "lore.db")
    add("DB 完整性", db.get("quick_check") == "ok", f"quick_check={db.get('quick_check')} messages={db.get('messages')}")
    add("schema 版本", db.get("user_version") == 1, f"user_version={db.get('user_version')}")
    add("待发任务", (db.get("pending_tasks") or 0) < 50, f"pending={db.get('pending_tasks')}（过多=发送卡住）")
    rq = H / "dafeiyu/run/outbound-retry.jsonl"
    rn = len([x for x in rq.read_text(encoding="utf-8").splitlines() if x.strip()]) if rq.exists() else 0
    add("发件重试队列", rn < 20, f"queued={rn}")
    bdir = H / "Desktop/小满/04-备份/auto"
    snaps = sorted(bdir.glob("lore-*.db"), key=lambda p: p.stat().st_mtime, reverse=True) if bdir.exists() else []
    age_h = (time.time() - snaps[0].stat().st_mtime) / 3600 if snaps else 999
    add("备份新鲜度", age_h < 48, f"latest={snaps[0].name if snaps else 'none'} age={age_h:.1f}h")
    ok = all(c["ok"] for c in checks)
    if a.json:
        print(json.dumps({"ok": ok, "checks": checks}, ensure_ascii=False, indent=1))
    else:
        for c in checks:
            print(("✅" if c["ok"] else "❌"), c["name"], "·", c["detail"])
        print("\n轨道体检：" + ("通过" if ok else "有失败项，先修再聊"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
