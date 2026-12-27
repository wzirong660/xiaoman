"""主动开口：窗口 / 安静时段 / 间隔 / 每天一次。"""
from __future__ import annotations
import datetime
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory
from domain.initiative import plan
from domain.tasks import ack_task, claim_due, due_tasks, kind_today


def _seed(session: str, at: datetime.datetime):
    """塞一对消息，at 可控（add_message_pair 用的是当前时间，测间隔不好用）。"""
    conn = sqlite3.connect(str(memory.DB))
    try:
        ts = at.timestamp()
        for role, content in (("user", "在吗"), ("assistant", "在的。")):
            conn.execute("INSERT INTO messages(session_id,role,content,at,meta,request_id,delivery) "
                         "VALUES(?,?,?,?,'','','')", (session, role, content, ts))
        conn.commit()
    finally:
        conn.close()


class T(TempDbMixin, unittest.TestCase):
    DAY = datetime.date(2026, 12, 7)

    def at(self, h, m=0):
        return datetime.datetime.combine(self.DAY, datetime.time(h, m))

    def test_quiet_hours(self):
        _seed("s", self.at(10))
        self.assertEqual(plan("s", now=self.at(23, 30)), {"skipped": "quiet"})
        self.assertEqual(plan("s", now=self.at(6, 0)), {"skipped": "quiet"})

    def test_outside_window(self):
        _seed("s", self.at(8))
        self.assertEqual(plan("s", now=self.at(8, 0)), {"skipped": "window"})
        self.assertEqual(plan("s", now=self.at(17, 45)), {"skipped": "window"})

    def test_no_history(self):
        self.assertEqual(plan("s", now=self.at(13)), {"skipped": "no_history"})

    def test_recent_chat_skips(self):
        _seed("s", self.at(11))          # 两小时前刚聊过
        self.assertEqual(plan("s", now=self.at(13)), {"skipped": "recent"})

    def test_window_closing(self):
        _seed("s", datetime.datetime.combine(self.DAY - datetime.timedelta(days=1), datetime.time(20)))
        self.assertEqual(plan("s", now=self.at(13, 57)), {"skipped": "window_closing"})

    def test_plan_twice_per_day(self):
        _seed("s", datetime.datetime.combine(self.DAY - datetime.timedelta(days=1), datetime.time(20)))
        r = plan("s", now=self.at(13), delay_min=5)
        self.assertIn("id", r)
        self.assertEqual(r["due"], "2026-12-07T13:05")
        self.assertTrue(kind_today("s", "initiative", self.DAY.isoformat()))
        # 已有一条 pending 没发，不能再排（13:12 两条只隔 3 秒的根因）
        self.assertEqual(plan("s", now=self.at(13, 10), delay_min=5), {"skipped": "pending"})
        # 任务到点才可领
        self.assertEqual(due_tasks("s", now=self.at(13, 4)), [])
        due = claim_due("s", now=self.at(13, 6))
        self.assertEqual(len(due), 1); ack_task(due[0]["id"], "s", False, "test")
        # 发完第一条后再排；一天最多三次；第四次才 already
        self.assertIn("id", plan("s", now=self.at(13, 10), delay_min=5))
        due = claim_due("s", now=self.at(13, 16)); ack_task(due[0]["id"], "s", False, "test")
        self.assertIn("id", plan("s", now=self.at(20), delay_min=5))
        self.assertEqual(plan("s", now=self.at(21, 30)), {"skipped": "already"})

    def test_delay_fits_window(self):
        _seed("s", datetime.datetime.combine(self.DAY - datetime.timedelta(days=1), datetime.time(20)))
        r = plan("s", now=self.at(13, 50), delay_min=60)   # 窗口 14:00 关，最多推到 13:59
        self.assertLessEqual(r["due"], "2026-12-07T14:00")


if __name__ == "__main__":
    unittest.main()
