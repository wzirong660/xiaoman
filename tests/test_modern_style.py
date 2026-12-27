"""现代聊天校准块：默认有，可关。"""
from __future__ import annotations
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.prompt import build

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp(); self._old = os.environ.pop("XIAOMAN_MODERN_STYLE", None)
    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_MODERN_STYLE", None)
        else: os.environ["XIAOMAN_MODERN_STYLE"] = self._old
        super().tearDown()
    def test_block(self):
        os.environ["XIAOMAN_MODERN_STYLE"]="1"
        s, _ = build("在干嘛", stage=2)
        self.assertIn("[现代聊天校准]", s[0]["content"])
    def test_off(self):
        os.environ["XIAOMAN_MODERN_STYLE"]="0"
        s, _ = build("在干嘛", stage=2)
        self.assertNotIn("[现代聊天校准]", s[0]["content"])
