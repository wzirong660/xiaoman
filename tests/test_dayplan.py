"""今天的生活流：有 day_plan 就进提示词，没有就不进。"""
from __future__ import annotations
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory
from domain.prompt import build


class T(TempDbMixin, unittest.TestCase):
    def test_plan_in_prompt(self):
        import datetime
        day = datetime.date.today().isoformat()
        memory.set_state("day_plan_day", day, session_id="s")
        memory.set_state("day_plan", json.dumps({
            "morning": "上午在素描课", "afternoon": "下午在画室",
            "evening": "晚上改画", "note": "松节油快没了",
            "mood": "有点烦，但还行", "events": ["画布又涨价了", "室友借走吹风机没还"]}, ensure_ascii=False), session_id="s")
        system = build("今天干嘛了", session_id="s", history=[], mode="daily", provider="deepseek")[0][0]["content"]
        self.assertIn("你今天的经历", system)
        self.assertIn("上午在素描课", system)
        self.assertIn("松节油快没了", system)
        self.assertIn("[她今天的心情", system)
        self.assertIn("画布又涨价了", system)

    def test_no_plan_no_block(self):
        system = build("今天干嘛了", session_id="s2", history=[], mode="daily", provider="deepseek")[0][0]["content"]
        self.assertNotIn("你今天的经历", system)


if __name__ == "__main__":
    unittest.main()
