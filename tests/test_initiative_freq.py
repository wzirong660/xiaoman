"""主动频率：每天最多 2 次、最小间隔 4 小时、早间窗口可用。"""
from __future__ import annotations
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import initiative, memory
from domain.tasks import ack_task, claim_due


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.sid = "qq_freq"
        memory.add_message_pair(self.sid, "早", "早啊")
        db = memory._db()
        old = datetime.datetime(2026, 12, 11, 5, 0).timestamp()
        db.execute("UPDATE messages SET at=? WHERE session_id=?", (old, self.sid))
        db.commit(); db.close()

    def test_two_per_day_and_windows(self):
        a = initiative.plan(self.sid, now=datetime.datetime(2026, 12, 11, 10, 0))
        self.assertIn("id", a)
        # 没发完不重复排
        self.assertEqual(initiative.plan(self.sid, now=datetime.datetime(2026, 12, 11, 10, 5)).get("skipped"), "pending")
        d1 = claim_due(self.sid, now=datetime.datetime(2026, 12, 11, 11, 0)); ack_task(d1[0]["id"], self.sid, False, "test")
        b = initiative.plan(self.sid, now=datetime.datetime(2026, 12, 11, 13, 0))
        self.assertIn("id", b)
        d2 = claim_due(self.sid, now=datetime.datetime(2026, 12, 11, 14, 0)); ack_task(d2[0]["id"], self.sid, False, "test")
        c = initiative.plan(self.sid, now=datetime.datetime(2026, 12, 11, 20, 0))
        self.assertIn("id", c)
        d = initiative.plan(self.sid, now=datetime.datetime(2026, 12, 11, 21, 30))
        self.assertEqual(d.get("skipped"), "already")

    def test_recent_message_blocks(self):
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE session_id=?",
                   (datetime.datetime(2026, 12, 11, 9, 30).timestamp(), self.sid))
        db.commit(); db.close()
        r = initiative.plan(self.sid, now=datetime.datetime(2026, 12, 11, 10, 0))
        self.assertEqual(r.get("skipped"), "recent")


if __name__ == "__main__":
    unittest.main()
