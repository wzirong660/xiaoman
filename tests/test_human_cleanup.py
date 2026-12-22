"""答题式起手清理：像"这个问题好大/我想想"的不留。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain.output import shape, strip_ai_preface

class T(unittest.TestCase):
    def test_problem_big(self):
        out = shape("啊，这问题好大。我想想…其实也没啥能拿出手的")
        self.assertNotIn("问题好大", out); self.assertNotIn("我想想", out)
        self.assertIn("其实", out)
    def test_ellipsis(self):
        out = shape("嗯……这个问题有点大。我想想啊\n大概是，日子挺具体的")
        self.assertNotIn("这个问题", out); self.assertNotIn("我想想", out)
    def test_normal_kept(self):
        self.assertEqual(strip_ai_preface("啊，今天好累"), "啊，今天好累")
        self.assertEqual(strip_ai_preface("嗯…要真有这俩小时"), "嗯…要真有这俩小时")
