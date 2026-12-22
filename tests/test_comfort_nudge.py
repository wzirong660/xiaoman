"""黄金集暴露：他说“我有点烦”不是自我贬低，别让安抚重写教她说“别这么说”。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import application.turn_service as ts

class T(unittest.TestCase):
    def test_nudge_conditional(self):
        self.assertIn("只有他说自己不好", ts.COMFORT_NUDGE)
        self.assertNotIn("“我在”“别这么说”这种", ts.COMFORT_NUDGE)

    def test_comfort_fix_uses_nudge(self):
        old_r, old_h = ts._rewrite, ts._need_comfort
        seen = {}
        try:
            ts._need_comfort = lambda his, out: True
            def fake(msgs, out, nudge, provider):
                seen["nudge"] = nudge
                return "我在。烦什么，说给我听"
            ts._rewrite = fake
            got = ts._comfort_fix([], "我有点烦", "怎么了", "p")
            self.assertIn("烦什么", got)
            self.assertIn("只有他说自己不好", seen["nudge"])
        finally:
            ts._rewrite = old_r
            ts._need_comfort = old_h
