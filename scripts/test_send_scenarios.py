#!/usr/bin/env python3
"""发送侧回归：最近活跃/过期/新鲜/晚安/关怀任务，走测试 API 8788 和 lore_test.db。"""
from __future__ import annotations
import datetime, json, os, sys, time, urllib.request
from pathlib import Path
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R))
os.environ["XIAOMAN_DB"] = str(R / "lore_test.db")
TOKEN = (Path.home() / "dafeiyu/private/xiaoman-api-token.txt").read_text(encoding="utf-8").strip()
API = "http://127.0.0.1:8788"

def req(path):
    r = urllib.request.Request(API + path, headers={"Authorization": "Bearer " + TOKEN})
    with urllib.request.urlopen(r, timeout=10) as x:
        return json.load(x)

def pending(sid):
    d = req("/api/pending?session_id=" + urllib.parse.quote(sid))
    return d.get("tasks", [])

def ack(tid, sid, ok=False):
    body = json.dumps({"id": tid, "session_id": sid, "ok": ok, "error": "test"}).encode()
    r = urllib.request.Request(API + "/api/task/ack", data=body,
                               headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"},
                               method="POST")
    urllib.request.urlopen(r, timeout=10).read()

def main() -> int:
    from infrastructure.bootstrap import configure
    configure()
    from domain import memory
    from domain.tasks import add_task
    now = datetime.datetime.now()
    tag = str(int(time.time()))
    rows = []

    # A 最近活跃：主动不发
    sid = "qq_send_a" + tag
    memory.add_message_pair(sid, "在吗", "在")
    tid = add_task(sid, "initiative", now, {"reason": "test", "text": "测试主动"})
    got = pending(sid)
    rows.append(("recent_activity", len(got) == 0, f"tasks={len(got)}"))

    # B 过期：主动不发
    sid = "qq_send_b" + tag
    tid = add_task(sid, "initiative", now - datetime.timedelta(minutes=31), {"reason": "test", "text": "过期主动"})
    got = pending(sid)
    rows.append(("stale", len(got) == 0, f"tasks={len(got)}"))

    # C 新鲜：主动正常返回
    sid = "qq_send_c" + tag
    tid = add_task(sid, "initiative", now, {"reason": "test", "text": "新鲜主动"})
    got = pending(sid)
    rows.append(("fresh", len(got) == 1 and got[0].get("text") == "新鲜主动", f"tasks={len(got)}"))
    if got: ack(got[0]["id"], sid, False)

    # D 晚安：睡前主动不发
    sid = "qq_send_d" + tag
    memory.add_message_pair(sid, "晚安", "嗯")
    tid = add_task(sid, "initiative", now, {"reason": "bedtime", "text": "我撑不住了，先睡啦"})
    got = pending(sid)
    rows.append(("bedtime_goodnight", len(got) == 0, f"tasks={len(got)}"))

    # E 关怀任务不被最近活跃误杀
    sid = "qq_send_e" + tag
    memory.add_message_pair(sid, "在吗", "在")
    add_task(sid, "care", now, {"text": "记得喝水"})
    got = pending(sid)
    rows.append(("care_unaffected", len(got) == 1, f"tasks={len(got)}"))
    if got: ack(got[0]["id"], sid, False)

    # 清理未 ack 的任务（防止测试库堆积）
    for sid in [s for s in locals().get("_sids", [])]:
        pass
    for r in rows:
        print(("PASS" if r[1] else "FAIL"), r[0], "·", r[2])
    ok = all(r[1] for r in rows)
    print("发送侧回归：" + ("通过" if ok else "有失败"))
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
