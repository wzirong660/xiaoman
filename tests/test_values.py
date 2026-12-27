"""底色吐字：默认有价值观选词块，可关。"""
from __future__ import annotations
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.prompt import build

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp(); self._old = os.environ.pop("XIAOMAN_VALUES", None)
    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_VALUES", None)
        else: os.environ["XIAOMAN_VALUES"] = self._old
        super().tearDown()
    def test_block_present(self):
        s, _ = build("你觉得钱重要吗", stage=2)
        self.assertIn("[底色·吐字]", s[0]["content"])
    def test_off(self):
        os.environ["XIAOMAN_VALUES"] = "0"
        s, _ = build("你觉得钱重要吗", stage=2)
        self.assertNotIn("[底色·吐字]", s[0]["content"])
if __name__ == "__main__": unittest.main()
