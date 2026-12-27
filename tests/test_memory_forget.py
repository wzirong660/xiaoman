"""记忆遗忘/删除权：should_forget 真删事件；静态不删；可按天删消息/事件；del-event。"""
from __future__ import annotations
import datetime, sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory

SID = "qq_forget_test"

class T(TempDbMixin, unittest.TestCase):
    def test_forget_events_deletes_old(self):
        old = time.time() - 60 * 86400
        memory.add_event("很久以前的一件小事", kind="日常", at=old, session_id=SID)
        memory.add_event("静态旧事", kind="日常", static=True, at=old, session_id=SID)
        memory.add_event("昨天的事", kind="日常", at=time.time() - 86400, session_id=SID)
        gone = memory.forget_events(SID)
        self.assertGreaterEqual(gone, 1)
        evs = [x["summary"] for x in memory.recent_events(20, include_static=True, session_id=SID)]
        self.assertNotIn("很久以前的一件小事", evs)
        self.assertIn("静态旧事", evs)
        self.assertIn("昨天的事", evs)

    def test_forget_day(self):
        d = datetime.date(2026, 12, 15)
        t = datetime.datetime.combine(d, datetime.time(10, 0)).timestamp()
        memory.add_message(SID, "user", "今天的话", at=t) if False else None
        memory.add_message(SID, "user", "今天的话")
        db = memory._db(); db.execute("UPDATE messages SET at=? WHERE session_id=?", (t, SID)); db.commit(); db.close()
        memory.add_event("今天的事件", kind="日常", at=t, session_id=SID)
        r = memory.forget_day(SID, "2026-12-15")
        self.assertGreaterEqual(r["messages"], 1); self.assertGreaterEqual(r["events"], 1)
        self.assertEqual(memory.recent_events(10, session_id=SID), [])
