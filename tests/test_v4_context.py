"""12-21 午饭/晚上事故回归：V4 要有上下文 + 餐/时段守卫；V3 反问“不是X吗”不能反着接。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import canary
from domain import memory
import application.turn_service as ts

SID = "qq_ctx_test"


class T(TempDbMixin, unittest.TestCase):
    def test_canary_context_and_meal_guard(self):
        memory.add_message_pair(SID, "OK", "嗯。你午饭吃的啥", request_id="r0")
        memory.add_message_pair(SID, "泡面\n嘿嘿", "又泡面。加蛋没", request_id="r1")
        ctx = canary._recent_context(SID, "泡面\n嘿嘿")
        self.assertTrue(any("午饭" in x["content"] for x in ctx))
        self.assertFalse(any("又泡面" in x["content"] for x in ctx))     # 当前轮被剔掉
        self.assertEqual(canary.meal_time_bad("泡面啊，你今晚就吃这个？", ctx, "泡面\n嘿嘿"), "meal_mismatch:午饭")
        self.assertEqual(canary.meal_time_bad("泡面啊，中午就吃这个？", ctx, "泡面\n嘿嘿"), "")
        self.assertEqual(canary.meal_time_bad("又泡面。加蛋没", ctx, "泡面\n嘿嘿"), "")

    def test_mouth_gets_original_reply(self):
        from brain import speaker as sp
        msgs = sp.build_messages("泡面\n嘿嘿", [{"role": "user", "content": "OK"}, {"role": "assistant", "content": "嗯。你午饭吃的啥"}],
                                 {"relationship_stage": 2}, {"withhold": False, "judgment": {"choice": "reply_short"},
                                  "chosen_stance": {"mode": "short", "label": "接住"}}, {"voice_core": ["短"]},
                                 memories=[], original_reply="又泡面。加蛋没")
        self.assertIn("original_reply", msgs[0]["content"])
        self.assertIn("又泡面。加蛋没", msgs[1]["content"])
        self.assertIn("午饭吃的啥", msgs[1]["content"])

    def test_original_reply_not_for_brain(self):
        from brain import decisions as dec
        msgs = dec.build_messages({"his": "在吗", "original_reply": "旧轨原句不要进大脑", "context": [{"role": "user", "content": "a"}]},
                                  {"relationship_stage": 2}, None)
        blob = msgs[1]["content"]
        self.assertNotIn("旧轨原句不要进大脑", blob)
        self.assertNotIn("original_reply", blob)

    def test_v3_correction_not_flip(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._correction_fix([], "不是午饭吗", "行，晚上整点热乎的", "p")
            self.assertEqual(out, "对，是午饭。")
            self.assertEqual(ts._correction_fix([], "不是午饭吗", "对，是午饭。你吃的泡面？", "p"), "")
            self.assertEqual(ts._correction_fix([], "今天吃啥", "行，晚上整点热乎的", "p"), "")
        finally:
            ts._rewrite = old
        ts._rewrite = lambda *a, **k: "对，是午饭，我说岔了。你吃的泡面？"
        try:
            out = ts._correction_fix([], "不是午饭吗", "行，晚上整点热乎的", "p")
            self.assertIn("午饭", out); self.assertNotIn("晚上", out)
        finally:
            ts._rewrite = old


if __name__ == "__main__":
    unittest.main()
