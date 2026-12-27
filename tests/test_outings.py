"""她离开学校/画室去周围转：出门有周期性，不是只有超市；出门能进提示词。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory, ownlife, prompt
from scripts import dayplan

SID = "qq_out_test"
DAY = datetime.date(2026, 12, 16)

class T(TempDbMixin, unittest.TestCase):
    def test_recent_outing_prevents_force(self):
        memory.set_state("life_days", json.dumps({"2026-12-14": "去江滩看日落，回来买了橘子"}, ensure_ascii=False), session_id=SID)
        chosen, need = dayplan._outing_choice(DAY, SID)
        self.assertTrue(chosen); self.assertFalse(need)
        memory.set_state("last_outing_day", "2026-12-15", session_id=SID)
        chosen, need = dayplan._outing_choice(DAY, SID)
        self.assertFalse(need)

    def test_no_outing_forces(self):
        memory.set_state("life_days", json.dumps({"2026-12-14": "在画室改静物，晚上在宿舍追剧"}, ensure_ascii=False), session_id=SID)
        chosen, need = dayplan._outing_choice(DAY, SID)
        self.assertTrue(need); self.assertTrue(chosen)
        p = dayplan.build_prompt(DAY, SID)
        self.assertIn("必须安排一次", p); self.assertIn("出门", p)

    def test_ownlife_has_non_art_outings(self):
        evs = [x for x, tags in ownlife.EVENTS if "out" in tags and "art" not in tags]
        self.assertGreaterEqual(len(evs), 8)
        self.assertTrue(any("江滩" in x or "粮道街" in x for x in evs))

    def test_outing_in_prompt(self):
        memory.set_state("day_plan_day", "2026-12-15", session_id=SID)
        memory.set_state("day_plan", json.dumps({"morning": "上午上课", "afternoon": "下午上课",
                                                 "evening": "去江滩", "outing": "去江滩看日落"}, ensure_ascii=False), session_id=SID)
        p, _ = prompt.build("最近去哪逛了", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 15, 21, 0))
        t = p[0]["content"]
        self.assertIn("[她今天出门了（事实）]", t)
        self.assertIn("江滩", t)
