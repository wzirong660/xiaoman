"""睡眠：时段判断 + quiet 不回 + short 迷糊回一句。"""
from __future__ import annotations
import datetime
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import sleep
import application.turn_service as ts


class PhaseTest(unittest.TestCase):
    def at(self, h, m):
        return datetime.datetime(2026, 12, 8, h, m)

    def test_window(self):
        os.environ.pop("XIAOMAN_SLEEP_MODE", None)
        self.assertFalse(sleep.is_asleep(self.at(23, 29)))
        self.assertTrue(sleep.is_asleep(self.at(23, 30)))
        self.assertTrue(sleep.is_asleep(self.at(3, 0)))
        self.assertTrue(sleep.is_asleep(self.at(7, 29)))
        self.assertFalse(sleep.is_asleep(self.at(7, 30)))
        self.assertFalse(sleep.is_asleep(self.at(15, 0)))

    def test_off(self):
        os.environ["XIAOMAN_SLEEP_MODE"] = "off"
        try:
            self.assertFalse(sleep.is_asleep(self.at(3, 0)))
        finally:
            os.environ.pop("XIAOMAN_SLEEP_MODE", None)

    def test_window_configurable(self):
        os.environ["XIAOMAN_SLEEP_START"] = "01:00"
        os.environ["XIAOMAN_SLEEP_END"] = "08:30"
        try:
            self.assertFalse(sleep.is_asleep(self.at(0, 30)))
            self.assertTrue(sleep.is_asleep(self.at(1, 0)))
            self.assertTrue(sleep.is_asleep(self.at(8, 29)))
            self.assertFalse(sleep.is_asleep(self.at(8, 30)))
            self.assertEqual(sleep.wake_at(self.at(2, 0)).isoformat(timespec="minutes"), "2026-12-08T08:30")
        finally:
            os.environ.pop("XIAOMAN_SLEEP_START", None)
            os.environ.pop("XIAOMAN_SLEEP_END", None)

    def test_invalid_window_falls_back(self):
        os.environ["XIAOMAN_SLEEP_START"] = "25:99"
        try:
            self.assertEqual(sleep.window()[0], sleep.DEFAULT_START)
        finally:
            os.environ.pop("XIAOMAN_SLEEP_START", None)

    def test_wake(self):
        self.assertEqual(sleep.wake_at(self.at(23, 45)).isoformat(timespec="minutes"), "2026-12-09T07:30")
        self.assertEqual(sleep.wake_at(self.at(3, 0)).isoformat(timespec="minutes"), "2026-12-08T07:30")


class QuietTest(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        os.environ["XIAOMAN_SLEEP_MODE"] = "quiet"

    def tearDown(self):
        os.environ.pop("XIAOMAN_SLEEP_MODE", None)
        super().tearDown()

    def test_quiet_does_not_call_model(self):
        def boom(*a, **k):
            raise AssertionError("quiet 模式不该调模型")
        with patch.object(ts, "llm_chat", side_effect=boom):
            r = ts.reply("在吗", history=[], trace=False, session_id="qq_sleep",
                         direct=True, now_dt=datetime.datetime(2026, 12, 8, 3, 0))
        self.assertEqual(r["reply"], "")
        self.assertTrue(r.get("silent"))
        self.assertIn("id", r["care_task"])          # 早上 07:30 回访

    def test_mode_from_state(self):
        from domain import memory
        memory.set_state("sleep_mode", "quiet", session_id="default")
        try:
            os.environ.pop("XIAOMAN_SLEEP_MODE", None)
            self.assertEqual(sleep.mode(), "quiet")
        finally:
            memory.set_state("sleep_mode", "", session_id="default")

    def test_short_mode_returns_sleepy_line(self):
        os.environ["XIAOMAN_SLEEP_MODE"] = "short"
        with patch.object(ts, "llm_chat", return_value="嗯，睡了。"):
            r = ts.reply("在吗", history=[], trace=False, session_id="qq_sleep2",
                         direct=True, now_dt=datetime.datetime(2026, 12, 8, 3, 0))
        self.assertEqual(r["reply"], "嗯，睡了。")
        self.assertEqual((r.get("sleep") or {}).get("mode"), "short")


if __name__ == "__main__":
    unittest.main()
