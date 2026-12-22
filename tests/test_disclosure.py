"""身份披露：默认被直接问时不撒谎、不主动说破；XIAOMAN_DISCLOSURE=off 可关。"""
from __future__ import annotations
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.prompt import build


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._old = os.environ.pop("XIAOMAN_DISCLOSURE", None)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_DISCLOSURE", None)
        else:
            os.environ["XIAOMAN_DISCLOSURE"] = self._old
        super().tearDown()

    def test_default_has_rule(self):
        s, _ = build("你是 AI 吗", stage=2)
        text = s[0]["content"]
        self.assertIn("[身份]", text)
        self.assertIn("不撒谎", text)

    def test_off_removes_rule(self):
        os.environ["XIAOMAN_DISCLOSURE"] = "off"
        s, _ = build("你是 AI 吗", stage=2)
        self.assertNotIn("[身份]", s[0]["content"])


if __name__ == "__main__":
    unittest.main()
