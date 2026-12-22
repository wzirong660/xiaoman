"""人设补丁：情绪示例按状态挑——崩/轻松/有心事，不是永远那三句。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory, prompt

SID = "qq_emo_range"
NOW = datetime.datetime(2026, 12, 16, 19, 0)

def _energy(day, val):
    memory.set_state("energy_state", json.dumps({"date": day, "energy": val, "boredom": 40}), session_id=SID)

class T(TempDbMixin, unittest.TestCase):
    def test_breakdown(self):
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps({
            "morning": "油画静物课，被陈老师当众挑刺，擦掉重来",
            "afternoon": "小组没人回，催到吵架",
            "evening": "画室改静物，还是不对，钱快没了",
            "note": "昨晚没睡好，今天又累又烦",
            "events": ["被老师当众批评", "小组拖了几天没人理", "画布又涨价", "昨晚熬夜"],
            "mood": "崩", "self_pick": "", "outing": ""}, ensure_ascii=False), session_id=SID)
        _energy("2026-12-16", 28)
        p = prompt.build("你还好吗", stage=2, session_id=SID, history=[], now_dt=NOW)[0][0]["content"]
        self.assertIn("绷不住", p)
        self.assertIn("一直没说话", p)               # 崩的例子被选中
        self.assertIn("别问我", p)
        self.assertIn("今天真有点绷不住", p)

    def test_relax(self):
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps({
            "morning": "没课睡到自然醒", "afternoon": "和室友拼奶茶",
            "evening": "傍晚去江滩看日落", "note": "江滩看日落", "events": [],
            "mood": "江边风很舒服", "outing": "傍晚去江滩看日落",
            "self_pick": "在江滩坐着看人遛狗，什么都不想"}, ensure_ascii=False), session_id=SID)
        _energy("2026-12-16", 70)
        p = prompt.build("你今天心情不错啊", stage=2, session_id=SID, history=[], now_dt=NOW)[0][0]["content"]
        self.assertIn("有点轻松", p)
        self.assertIn("心情不错", p); self.assertIn("奶茶", p)

    def test_neutral(self):
        p = prompt.build("在干嘛", stage=2, session_id=SID, history=[], now_dt=NOW)[0][0]["content"]
        self.assertIn("脑子里事多", p)
        self.assertNotIn("今天真有点绷不住", p)
