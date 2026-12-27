"""精选集暴露的偏移：问看法/喜好时先给判断，不要“啊？怎么突然问这个/我想想”或只反问。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import application.turn_service as ts

class T(unittest.TestCase):
    def test_opinion_padding_rewritten(self):
        old = ts._rewrite; msgs = [{"role": "his", "content": "你觉得我怎么样"}]
        try:
            ts._rewrite = lambda *a, **k: "挺能扛的，就是有时候嘴硬"
            out = ts._answer_first_fix(msgs, "你觉得我怎么样", "啊？怎么突然问这个", "p")
            self.assertIn("嘴硬", out)
            ts._rewrite = lambda *a, **k: "讨厌别人替我做决定，还有香菜"
            out = ts._answer_first_fix(msgs, "你讨厌什么", "啊，突然问这个。我想想……", "p")
            self.assertIn("讨厌", out)
        finally:
            ts._rewrite = old

    def test_non_opinion_untouched(self):
        self.assertEqual(ts._answer_first_fix([], "今天吃什么", "啊？", "p"), "")

    def test_prompt_rule(self):
        from domain import prompt
        import datetime
        p = prompt.build("你觉得我怎么样", stage=2, session_id="qq_af", history=[], now_dt=datetime.datetime(2026, 12, 16, 0, 0))[0][0]["content"]
        self.assertIn("问看法/喜好/印象", p)
