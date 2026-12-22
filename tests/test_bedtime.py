"""睡前一信：最近聊过 + 亲近 + 窗口内 + 概率；没聊过/不亲近/窗口外不发。"""
from __future__ import annotations
import datetime
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import initiative, memory


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._old = os.environ.get("XIAOMAN_BEDTIME_PROB")
        os.environ["XIAOMAN_BEDTIME_PROB"] = "1"
        self.sid = "qq_bed"
        memory.set_state("relationship_stage", "2", session_id=self.sid)
        memory.add_message_pair(self.sid, "在吗", "在")
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE session_id=?",
                   (datetime.datetime(2026, 12, 11, 22, 0).timestamp(), self.sid))
        db.commit(); db.close()

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_BEDTIME_PROB", None)
        else:
            os.environ["XIAOMAN_BEDTIME_PROB"] = self._old
        super().tearDown()

    def test_sends_when_recent_and_close(self):
        r = initiative.plan_bedtime(self.sid, now=datetime.datetime(2026, 12, 11, 23, 10))
        self.assertIn("id", r)
        self.assertEqual(r.get("reason"), "bedtime")

    def test_skips_without_recent_chat(self):
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE session_id=?",
                   (datetime.datetime(2026, 12, 10, 8, 0).timestamp(), self.sid))
        db.commit(); db.close()
        r = initiative.plan_bedtime(self.sid, now=datetime.datetime(2026, 12, 11, 23, 10))
        self.assertEqual(r.get("skipped"), "no_recent_chat")

    def test_skips_outside_window(self):
        r = initiative.plan_bedtime(self.sid, now=datetime.datetime(2026, 12, 11, 20, 0))
        self.assertEqual(r.get("skipped"), "not_bedtime")

    def test_prompt_has_bedtime_cue(self):
        from domain.prompt import build
        s, _ = build("在吗", stage=2, now_dt=datetime.datetime(2026, 12, 11, 23, 10))
        self.assertIn("[快睡了]", s[0]["content"])


if __name__ == "__main__":
    unittest.main()
