"""她的立场：命中话题时注入，不命中不注入；立场是"可不同意"的。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import stance
from domain.prompt import build

class T(TempDbMixin, unittest.TestCase):
    def test_block(self):
        b = stance.block("你觉得钱重要吗")
        self.assertIn("[她的立场", b); self.assertIn("钱", b)
        self.assertEqual(stance.block("在吗"), "")
    def test_prompt_has_stance(self):
        s, _ = build("你觉得钱重要吗", stage=2)
        self.assertIn("[她的立场", s[0]["content"])

    def test_consistency_previous(self):
        from domain import stance
        stance.record("qq_st", "你觉得钱重要吗", "重要，但不接委屈自己的活")
        prev = stance.previous("qq_st", "那你会为了钱接委屈的活吗")
        self.assertIn("你以前说过", prev)
        s, _ = build("那你会为了钱接委屈的活吗", stage=2, session_id="qq_st")
        self.assertIn("[你以前说过", s[0]["content"])

    def test_diversity_rule(self):
        s, _ = build("在干嘛", stage=2)
        self.assertIn("[别老拿画举例]", s[0]["content"])
if __name__ == "__main__": unittest.main()
