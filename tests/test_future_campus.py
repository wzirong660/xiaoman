"""长期打算 + 校园关系线：默认没定但会打听；室友/老师/社团能聊；日计划带 future。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import future, prompt
from scripts import dayplan

SID = "qq_future_test"

class T(TempDbMixin, unittest.TestCase):
    def test_future_default_and_step(self):
        f = future.ensure_future(SID, "2026-12-16")
        self.assertEqual(f["choice"], "还没定")
        self.assertTrue(f["next"])
        future.record_step(SID, "2026-12-16", "问了学长考研的事")
        f2 = future.ensure_future(SID, "2026-12-16")
        self.assertTrue(any("考研" in x["what"] for x in f2["explored"]))

    def test_prompt_future_and_people(self):
        future.ensure_future(SID, "2026-12-16")
        p, _ = prompt.build("你以后打算考研还是工作", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 21, 0))
        t = p[0]["content"]
        self.assertIn("[她的长期打算", t); self.assertIn("还没定", t); self.assertIn("查目标院校", t)
        p2, _ = prompt.build("你室友小唐最近怎么样", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 21, 0))
        t2 = p2[0]["content"]
        self.assertIn("[她的校园关系", t2); self.assertIn("小唐", t2); self.assertIn("陈老师", t2)

    def test_dayplan_records_future(self):
        payload = {"morning": "上课", "afternoon": "上课", "evening": "宿舍", "campus": "早八点名",
                   "future": "问了学长考研的事", "note": "", "mood": "", "events": []}
        with patch("infrastructure.llm.chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = dayplan.run("2026-12-16", SID, force=True)
        self.assertEqual(r["plan"]["future"], "问了学长考研的事")
        f = future.ensure_future(SID, "2026-12-16")
        self.assertTrue(any("考研" in x["what"] for x in f["explored"]))
