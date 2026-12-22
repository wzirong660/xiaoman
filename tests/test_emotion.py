"""她的情绪：有来由、会崩、会松；不是随机标签；私人版允许情绪性表达。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import emotion, memory, prompt, safety

SID = "qq_emotion_test"
NOW = datetime.datetime(2026, 12, 16, 19, 0)

def _plan(**kw):
    p = {"morning": "油画静物课，被陈老师当众挑刺", "afternoon": "当代艺术概述，小组分工",
         "evening": "傍晚去江滩看日落", "note": "中午奶茶", "mood": "老师挑刺有点闷，但奶茶甜了一下",
         "events": ["上午被陈老师当众说背景脏", "下午小组没人回消息"], "campus": "小组分工",
         "self_pick": "在江滩坐着看人遛狗，什么都不想", "outing": "傍晚去江滩看日落", "future": "回画室碰到学长"}
    p.update(kw); return p

class T(TempDbMixin, unittest.TestCase):
    def _seed(self, plan):
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps(plan, ensure_ascii=False), session_id=SID)

    def test_overload_can_breakdown(self):
        plan = _plan(morning="油画静物课，被陈老师当众挑刺，擦掉重来", afternoon="小组没人回，催到吵架",
                     evening="画室改静物，还是不对，钱快没了", note="昨晚没睡好，今天又累又烦",
                     events=["被老师当众批评", "小组拖了几天没人理", "画布又涨价", "昨晚熬夜"], mood="崩",
                     self_pick="", outing="")
        self._seed(plan)
        memory.set_state("energy_state", json.dumps({"date": "2026-12-16", "energy": 28, "boredom": 60}), session_id=SID)
        em = emotion.current(SID, NOW)
        self.assertTrue(em["can_breakdown"]); self.assertIn("绷不住", em["label"]); self.assertGreaterEqual(em["load"], 60)
        p = prompt.build("在干嘛", stage=2, session_id=SID, history=[], now_dt=NOW)[0][0]["content"]
        self.assertIn("[她此刻的情绪", p); self.assertIn("绷不住", p); self.assertIn("我今天不想撑了", p)
        self.assertIn("[情绪自由]", p)

    def test_relax_day(self):
        self._seed(_plan(mood="江边风很舒服", events=[], morning="没课睡到自然醒", afternoon="和室友拼奶茶",
                         note="江滩看日落", outing="傍晚去江滩看日落", self_pick="在江滩坐着看人遛狗，什么都不想"))
        memory.set_state("energy_state", json.dumps({"date": "2026-12-16", "energy": 70, "boredom": 20}), session_id=SID)
        em = emotion.current(SID, NOW)
        self.assertTrue(em["relax"]); self.assertGreaterEqual(em["valence"], 0.1); self.assertFalse(em["can_breakdown"])
        self.assertIn("松", em["label"])

    def test_cooling_hurts(self):
        self._seed(_plan())
        memory.set_state("cooling_until", str(NOW.timestamp() + 3600), session_id=SID)
        memory.set_state("cooling_started", str(NOW.timestamp()), session_id=SID)
        memory.set_state("cooling_reason", "老妈子来了", session_id=SID)
        em = emotion.current(SID, NOW)
        self.assertIn("受伤", em["label"]); self.assertLess(em["valence"], 0)

    def test_prompt_emotion_examples_and_own_thoughts(self):
        self._seed(_plan())
        p = prompt.build("在干嘛", stage=2, session_id=SID, history=[], now_dt=NOW)[0][0]["content"]
        self.assertIn("[情绪自由]", p); self.assertIn("[情绪的样子", p)
        self.assertIn("有自己的想法/偏见/喜好", p); self.assertIn("不想哄人", p)
        self.assertIn("[她此刻的情绪", p)

    def test_personal_ideation_vs_public(self):
        import os
        old = os.environ.get("XIAOMAN_SAFETY_PROFILE")
        try:
            os.environ["XIAOMAN_SAFETY_PROFILE"] = "personal"
            self.assertEqual(safety.classify_outbound("我不想活了"), "")
            self.assertEqual(safety.classify_outbound("我割腕了"), "crisis")
            os.environ["XIAOMAN_SAFETY_PROFILE"] = "public"
            self.assertEqual(safety.classify_outbound("我不想活了"), "crisis")
            self.assertEqual(safety.classify_outbound("我割腕了"), "crisis")
        finally:
            if old is None: os.environ.pop("XIAOMAN_SAFETY_PROFILE", None)
            else: os.environ["XIAOMAN_SAFETY_PROFILE"] = old
