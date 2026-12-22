"""她更像大三学生：校园事每天有、时间线/六级/期末/考研选择进提示词、日常不是只有画室。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory, ownlife, prompt
from scripts import dayplan

SID = "qq_campus_test"
DAY = datetime.date(2026, 12, 16)

class T(TempDbMixin, unittest.TestCase):
    def test_campus_in_dayplan_prompt(self):
        p = dayplan.build_prompt(DAY, SID)
        self.assertIn("大三学生", p); self.assertIn("campus", p)
        self.assertIn("六级", p); self.assertIn("考研/保研/实习", p)

    def test_campus_fallback_when_missing(self):
        payload = {"morning": "上课", "afternoon": "上课", "evening": "宿舍", "note": "", "mood": "", "events": []}
        with patch("infrastructure.llm.chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = dayplan.run(DAY.isoformat(), SID, force=True)
        self.assertTrue(r["plan"].get("campus"))
        self.assertTrue(any(r["plan"]["campus"] == x or x == r["plan"]["campus"] for x in r["plan"].get("events", [])))

    def test_campus_prompt_blocks(self):
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps({"morning": "上课", "afternoon": "上课", "evening": "宿舍",
                                                 "campus": "早八点名被点到；小组PPT没人做",
                                                 "self_pick": "给年糕挑猫抓板"}, ensure_ascii=False), session_id=SID)
        p, _ = prompt.build("你以后打算考研还是工作", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 21, 0))
        t = p[0]["content"]
        self.assertIn("[大学生活]", t)
        self.assertIn("[她的学生时间线]", t); self.assertIn("六级", t); self.assertIn("她还没定", t)
        self.assertIn("[她今天校园里的事", t); self.assertIn("点名", t)
        self.assertIn("2026-12-12", t); self.assertIn("2026-12-19", t); self.assertIn("静物结课", t)
        p2, _ = prompt.build("你最近作业多吗", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 21, 0))
        self.assertIn("静物结课", p2[0]["content"])

    def test_ownlife_campus_events(self):
        tags = {t for _, ts in ownlife.EVENTS for t in ts}
        self.assertIn("campus", tags)
        evs = [x for x, ts in ownlife.EVENTS if "campus" in ts]
        self.assertGreaterEqual(len(evs), 10)
