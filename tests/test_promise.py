"""预约/提醒：只认明确时间，宁可不记也别乱提醒。"""
from __future__ import annotations
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.promise import parse, maybe_schedule
from domain import tasks


class T(TempDbMixin, unittest.TestCase):
    NOW = datetime.datetime(2026, 12, 8, 15, 0)

    def test_parse_cases(self):
        self.assertEqual(parse("明天下午三点提醒我交作业", self.NOW).isoformat(timespec="minutes"),
                         "2026-12-09T15:00")
        self.assertEqual(parse("今晚八点叫我", self.NOW).isoformat(timespec="minutes"),
                         "2026-12-08T20:00")
        self.assertEqual(parse("30分钟后提醒我喝水", self.NOW).isoformat(timespec="minutes"),
                         "2026-12-08T15:30")
        self.assertEqual(parse("明天早上八点半叫我", self.NOW).isoformat(timespec="minutes"),
                         "2026-12-09T08:30")
        self.assertEqual(parse("后天上午十点叫我", self.NOW).isoformat(timespec="minutes"),
                         "2026-12-10T10:00")

    def test_vague_time_is_ignored(self):
        self.assertIsNone(parse("提醒我别忘了", self.NOW))
        self.assertIsNone(parse("明天提醒我", self.NOW))

    def test_schedule_creates_task(self):
        r = maybe_schedule("明天下午三点提醒我交作业", "qq_t", now=self.NOW)
        self.assertIn("id", r)
        self.assertEqual(r["due"], "2026-12-09T15:00")
        due = tasks.due_tasks("qq_t", now=datetime.datetime(2026, 12, 9, 15, 1))
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["kind"], "promise")

    def test_no_trigger_no_task(self):
        self.assertIsNone(maybe_schedule("明天下午三点的课", "qq_t", now=self.NOW))
        self.assertEqual(tasks.due_tasks("qq_t", now=self.NOW + datetime.timedelta(days=2)), [])


    def test_statement_not_a_promise(self):
        """只是陈述（我记得…/我有课）不该变成提醒。"""
        now = datetime.datetime(2026, 12, 10, 15, 0)
        self.assertIsNone(maybe_schedule("我记得明天下午三点有课", "s", now))
        self.assertIsNone(maybe_schedule("明天下午三点我有课", "s", now))
        self.assertIsNone(maybe_schedule("到点了叫我", "s", now))

    def test_explicit_reminder(self):
        now = datetime.datetime(2026, 12, 10, 15, 0)
        got = maybe_schedule("明天下午三点提醒我交作业", "s2", now)
        self.assertIsNotNone(got)
        self.assertTrue(got["due"].startswith("2026-12-11"))

    def test_you_remember(self):
        now = datetime.datetime(2026, 12, 10, 15, 0)
        self.assertIsNotNone(maybe_schedule("你记得明天下午三点叫我", "s3", now))


if __name__ == "__main__":
    unittest.main()
