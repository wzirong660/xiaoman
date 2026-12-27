"""生活实感：此刻用当天日程，不再回"普通的一天"。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory, prompt

class T(TempDbMixin, unittest.TestCase):
    def test_current_from_plan(self):
        sid="qq_life"; now=datetime.datetime(2026,12,14,16,30)
        memory.set_state("day_plan_day","2026-12-14",session_id=sid)
        memory.set_state("day_plan",json.dumps({"morning":"上午素描课","afternoon":"下午上美术史","evening":"晚上改静物","note":"画布涨价"},ensure_ascii=False),session_id=sid)
        s,_=prompt.build("在干嘛",stage=2,session_id=sid,now_dt=now)
        text=s[0]["content"]
        self.assertIn("[此刻] 下午上美术史",text)
        self.assertNotIn("[此刻] 普通的一天",text)
    def test_evening(self):
        sid="qq_life2"; now=datetime.datetime(2026,12,14,20,0)
        memory.set_state("day_plan_day","2026-12-14",session_id=sid)
        memory.set_state("day_plan",json.dumps({"morning":"a","afternoon":"b","evening":"晚上在画室改静物"},ensure_ascii=False),session_id=sid)
        s,_=prompt.build("你在干嘛",stage=2,session_id=sid,now_dt=now)
        self.assertIn("[此刻] 晚上在画室改静物",s[0]["content"])
