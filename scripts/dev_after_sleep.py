#!/usr/bin/env python3
"""他睡后 30–120 分钟，通过 QQ 发一条开发引导（kind=dev，不写关系记忆）。

判定：最后一条用户消息是晚安/去睡；距离最后消息 >=30 分钟且 <=2 小时；
当前 20:00–06:00；今天还没发过。
"""
from __future__ import annotations
import argparse, sys, time
from pathlib import Path
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
from infrastructure.bootstrap import configure; configure()
from domain import dev_guide
from domain.flags import dev_enabled
from application import dev_service
from domain.memory import recent_messages, last_message_at
from domain.tasks import add_task

GOOD = ("晚安", "睡了", "去睡", "先睡", "睡觉", "困了")


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
    if not dev_enabled():
        if a.dry: print("dev_disabled")
        return 0
    owner_file = Path.home() / "dafeiyu/private/owner-qq.txt"
    owner = owner_file.read_text(encoding="utf-8").strip() if owner_file.exists() else ""
    if not owner:
        return 2
    sid = f"qq_{owner}"
    msgs = recent_messages(sid, limit=8)
    users = [m.get("content") or "" for m in msgs if m.get("role") == "user"]
    last_user = users[-1] if users else ""
    last_at = last_message_at(sid)
    age = time.time() - last_at
    hour = time.localtime().tm_hour
    d = dev_guide._load(); today = time.strftime("%Y-%m-%d")
    reason = ""
    if not any(w in last_user for w in GOOD): reason = "last_user_not_goodnight"
    elif not (1800 <= age <= 7200): reason = f"age={age/60:.0f}min"
    elif not (hour >= 20 or hour < 6): reason = f"hour={hour}"
    elif d.get("last_dev_day") == today: reason = "already_today"
    if reason:
        if a.dry: print("skip:", reason, "| last_user=", last_user[:20])
        return 0
    text = dev_service.daily()
    if a.dry:
        print("would send:\n" + text); return 0
    add_task(sid, "dev", time.time(), {"text": text})
    d["last_dev_day"] = today; dev_guide._save(d)
    print("queued")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
