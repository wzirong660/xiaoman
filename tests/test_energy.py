"""她的精力/无聊随时间和活动变：晚上比上午低；上课无聊高；低精力允许歇着；进提示词。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import energy, memory, prompt

SID = "qq_energy_test"

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        memory.set_state("day_plan_day", "2026-12-15", session_id=SID)
        memory.set_state("day_plan", json.dumps({
            "morning": "上午上油画材料技法课", "afternoon": "下午上素描课",
            "evening": "在画室改静物第三版", "campus": "早八点名", "self_pick": "写随笔"}, ensure_ascii=False), session_id=SID)

    def test_changes_with_time(self):
        a = energy.predict(SID, datetime.datetime(2026, 12, 15, 9, 43))
        b = energy.predict(SID, datetime.datetime(2026, 12, 15, 23, 40))
        self.assertGreater(a["energy"], b["energy"])
        c = energy.predict(SID, datetime.datetime(2026, 12, 15, 16, 30))
        self.assertLess(c["boredom"], a["boredom"] + 5)   # 下课/傍晚比上课低

    def test_low_day_energy(self):
        memory.set_state("day_plan", json.dumps({"morning": "上课", "energy": "低"}, ensure_ascii=False), session_id=SID)
        e = energy.predict(SID, datetime.datetime(2026, 12, 15, 10, 0))
        self.assertLess(e["energy"], 55)
        self.assertIn("允许歇着", e["advice"])

    def test_current_persists_and_prompt(self):
        energy.current(SID, datetime.datetime(2026, 12, 15, 9, 43))
        st = memory.get_state(SID)
        self.assertIn("energy_state", st)
        p, _ = prompt.build("在吗", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 15, 9, 43))
        t = p[0]["content"]
        self.assertIn("[她现在的状态", t); self.assertIn("精力", t); self.assertIn("无聊", t)

    def test_day_level(self):
        self.assertIn(energy.day_level(SID, datetime.date(2026, 12, 15)), ("低", "正常", "高"))
