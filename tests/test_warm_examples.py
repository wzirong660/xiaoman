"""回法示例：默认注入，随机抽两条，可关。"""
from __future__ import annotations
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.prompt import build

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp(); self._old = os.environ.pop("XIAOMAN_WARM_EXAMPLES", None)
    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_WARM_EXAMPLES", None)
        else: os.environ["XIAOMAN_WARM_EXAMPLES"] = self._old
        super().tearDown()
    def test_default(self):
        s, _ = build("在干嘛", stage=2)
        self.assertIn("[回法的样子", s[0]["content"])
    def test_off(self):
        os.environ["XIAOMAN_WARM_EXAMPLES"]="0"
        s, _ = build("在干嘛", stage=2)
        self.assertNotIn("[回法的样子", s[0]["content"])
