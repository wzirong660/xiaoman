"""她自己的生活小事：按天确定性、只在问到她日子时注入。"""
from __future__ import annotations
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import ownlife


class T(TempDbMixin, unittest.TestCase):
    def test_deterministic_same_day(self):
        d = datetime.datetime(2026, 12, 8, 10, 0)
        self.assertEqual(ownlife.pick_events(d), ownlife.pick_events(d))
        self.assertTrue(ownlife.pick_events(d)[0])

    def test_different_days_differ(self):
        days = [ownlife.pick_events(datetime.datetime(2026, 12, 8) + datetime.timedelta(days=i))[0]
                for i in range(10)]
        self.assertGreater(len(set(days)), 3)

    def test_prompt_injects_only_when_asked(self):
        from domain.prompt import build
        asked, _ = build("今天干嘛了", session_id="s", history=[])
        chit, _ = build("在吗", session_id="s", history=[])
        self.assertIn("她今天的一件小事", asked[0]["content"])
        self.assertNotIn("她今天的一件小事", chit[0]["content"])


if __name__ == "__main__":
    unittest.main()
