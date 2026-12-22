"""决策记录：只记录、字段稳定、不改变回复。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import decision


class T(TempDbMixin, unittest.TestCase):
    def test_fields(self):
        d = decision.record("我难受", mode="emotional", stage=2)
        for k in ("act", "route", "intent", "tone", "stage", "ask_allowed", "own_topic", "burst"):
            self.assertIn(k, d)
        self.assertEqual(d["route"], "emotional")
        self.assertEqual(d["tone"], "软")

    def test_short_his(self):
        self.assertEqual(decision.record("嗯", mode="daily", stage=1)["act"], "reply_short")

    def test_question_no_ask_back(self):
        self.assertFalse(decision.record("你在干嘛？", mode="daily", stage=1)["ask_allowed"])

    def test_record_only(self):
        with patch("application.turn_service.llm_chat", return_value="嗯，我在"):
            import application.turn_service as ts
            r = ts.reply("今天好累", history=[], trace=False, session_id="qq_dec", direct=True)
        self.assertIn("decision", r)
        self.assertEqual(r["reply"], "嗯，我在")


if __name__ == "__main__":
    unittest.main()


class Plan(TempDbMixin, unittest.TestCase):
    def test_plan_comfort(self):
        from domain import decision
        p = decision.plan("我难受", mode="emotional", stage=2)
        self.assertIn("先接住", p["hint"])
        self.assertTrue(p["tone"])

    def test_plan_avoid_paint(self):
        from domain import decision
        p = decision.plan("今天没课干嘛")
        # 正向话题指令（裸否定对模型无效，见 docs/05 W4）
        self.assertIn("先聊他的事", p["hint"])
        self.assertNotIn("别把话拐回画", p["hint"])

    def test_plan_short(self):
        from domain import decision
        p = decision.plan("嗯", mode="daily")
        self.assertIn("你也短", p["hint"])
