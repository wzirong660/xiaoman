"""寒假安排、游戏/追剧、回家：放假前/考试周/在宜昌家里；不是只有画画。"""
from __future__ import annotations
import datetime, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import ownlife, prompt, world
from scripts import dayplan

SID = "qq_break_test"

class T(TempDbMixin, unittest.TestCase):
    def test_phases(self):
        self.assertEqual(world.vacation(datetime.date(2026, 12, 15)).get("phase"), "pre")
        self.assertEqual(world.vacation(datetime.date(2026, 12, 30)).get("phase"), "exam")
        self.assertEqual(world.vacation(datetime.date(2027, 1, 15)).get("phase"), "break")
        self.assertEqual(world.vacation(datetime.date(2027, 3, 1)).get("phase"), "")

    def test_break_dayplan(self):
        p = dayplan.build_prompt(datetime.date(2027, 1, 15), SID)
        self.assertIn("寒假", p); self.assertIn("宜昌", p)
        self.assertIn("打游戏/追剧", p)
        self.assertIn("必须安排一次出门/串门", p)
        self.assertNotIn("有课必须上课", p)

    def test_pre_break_dayplan(self):
        p = dayplan.build_prompt(datetime.date(2026, 12, 16), SID)
        self.assertIn("放假前", p); self.assertIn("回宜昌", p)
        self.assertIn("期末", p)

    def test_vacation_prompt(self):
        p, _ = prompt.build("寒假怎么安排", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2027, 1, 15, 12, 0))
        t = p[0]["content"]
        self.assertIn("[她的假期安排]", t); self.assertIn("宜昌", t); self.assertIn("打游戏/追剧", t)
        p2, _ = prompt.build("什么时候放假", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 15, 12, 0))
        t2 = p2[0]["content"]
        self.assertIn("[她的假期安排]", t2); self.assertIn("回宜昌", t2)
        p3, _ = prompt.build("在吗", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 15, 12, 0))
        self.assertNotIn("[她的假期安排]", p3[0]["content"])

    def test_games_dramas_in_ownlife(self):
        tags = {t for _, ts in ownlife.EVENTS for t in ts}
        self.assertIn("game", tags); self.assertIn("drama", tags)
