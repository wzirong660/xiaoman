"""expression_mode：只在显式传入时注入，不改变默认提示词。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.prompt import build

class T(TempDbMixin, unittest.TestCase):
    def test_mode_injected(self):
        s, _ = build("今天好累", stage=2, expression_mode="care")
        text = s[0]["content"]
        self.assertIn("[这轮表达]", text); self.assertIn("关心", text)
    def test_default_not_injected(self):
        s, _ = build("今天好累", stage=2)
        self.assertNotIn("[这轮表达]", s[0]["content"])
