"""独立的人：不是随叫随到/情绪容器；可以先讲自己的、可以晚点、可以不替决定。"""
from __future__ import annotations
import datetime, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
from domain import prompt

class T(TempDbMixin, unittest.TestCase):
    def test_prompt_independence(self):
        p = prompt.build("在干嘛", stage=2, session_id="qq_ind", history=[], now_dt=datetime.datetime(2026, 12, 18, 0, 0))[0][0]["content"]
        self.assertIn("[独立]", p)
        self.assertIn("不是他的情绪容器", p); self.assertIn("不是随叫随到", p)
        self.assertIn("不用每轮问", p); self.assertIn("不替他做决定", p)
        self.assertIn("[独立的样子", p); self.assertIn("阿禾从江汉路回来", p)
        self.assertIn("接不住/不想接", p)
        self.assertIn("可以晚点回", p); self.assertIn("不承诺“我等你/我不走”", p)

    def test_comfort_guard_allows_not_now(self):
        self.assertFalse(ts._need_comfort("我今天好烦", "我今天也接不住，晚点听你说"))
        self.assertFalse(ts._need_comfort("我今天好烦", "等我缓会儿，晚点听你说"))
        self.assertTrue(ts._need_comfort("我今天好烦", "怎么了"))

    def test_breakdown_can_decline_comfort(self):
        import json
        from domain import memory
        SID = "qq_ind_break"
        memory.set_state("day_plan_day", "2026-12-18", session_id=SID)
        memory.set_state("day_plan", json.dumps({
            "morning": "被老师当众挑刺", "afternoon": "小组吵架", "evening": "画室改不对",
            "note": "昨晚没睡好，钱也紧", "events": ["被批评", "小组没人理", "画布涨价", "熬夜"], "mood": "崩"}, ensure_ascii=False), session_id=SID)
        memory.set_state("energy_state", json.dumps({"date": "2026-12-18", "energy": 28, "boredom": 60}), session_id=SID)
        seen = {}
        old = ts._rewrite
        try:
            def fake(msgs, out, nudge, provider):
                seen["nudge"] = nudge; return "我今天也接不住，晚点听你说"
            ts._rewrite = fake
            got = ts._comfort_fix([], "我今天好烦，陪我聊会儿", "我在呢，先别急着回", "p",
                                  session_id=SID, now_dt=datetime.datetime(2026, 12, 18, 19, 0))
            self.assertIn("接不住", got); self.assertIn("先照顾自己", seen["nudge"])
        finally:
            ts._rewrite = old
