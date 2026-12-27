"""连续问句兜底：一句话两个以上问号会被重写成最多一个。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import application.turn_service as ts


class T(unittest.TestCase):
    def test_two_questions_rewritten(self):
        with patch.object(ts, "_rewrite", return_value="在呢，刚下课。你呢？"):
            out = ts._question_fix([], "在吗", "在吗？吃了吗？", "deepseek-pro")
        self.assertEqual(out.count("？"), 1)

    def test_single_question_untouched(self):
        self.assertEqual(ts._question_fix([], "在吗", "在呢，你呢？", "deepseek-pro"), "")


if __name__ == "__main__":
    unittest.main()
