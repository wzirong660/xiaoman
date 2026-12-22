"""深聊：关键词能识别，提示词里给深聊动作与长度放宽。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import playbook
from domain.prompt import build


class T(TempDbMixin, unittest.TestCase):
    def test_detect_deep(self):
        self.assertEqual(playbook.detect("你觉得人生的意义是什么"), "deep")
        self.assertEqual(playbook.detect("我最近有点焦虑，想到以后就害怕"), "deep")

    def test_prompt_has_deep_block(self):
        s, _ = build("你觉得人生的意义是什么", stage=2)
        self.assertIn("[深聊]", s[0]["content"])
        self.assertIn("60–80 字", s[0]["content"])


if __name__ == "__main__":
    unittest.main()
