"""direct 轻量语义检查：无记忆不说"我记得"；不替他说。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import turn_service as ts

class T(TempDbMixin, unittest.TestCase):
    def test_fake_memory(self):
        old=ts._rewrite; ts._rewrite=lambda *a, **k: "我记不清了，你再说一遍"
        try:
            out=ts._direct_guard([], "在吗", "我记得你上次说过", [], "qq_d", "deepseek-pro")
            self.assertIn("记不清", out)
        finally: ts._rewrite=old
    def test_speaks_for_him(self):
        old=ts._rewrite; ts._rewrite=lambda *a, **k: "你咋了"
        try:
            out=ts._direct_guard([], "在吗", "你就是不想理我", [], "qq_d", "deepseek-pro")
            self.assertIn("咋了", out)
        finally: ts._rewrite=old
    def test_normal(self):
        self.assertEqual(ts._direct_guard([], "在吗", "在呢，咋了", [], "qq_d", "deepseek-pro"), "")
