"""开发人格 / 回访开关：默认开，生产可关。"""
from __future__ import annotations
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import flags, care

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._dev = os.environ.get("XIAOMAN_DEV"); self._care = os.environ.get("XIAOMAN_CARE")
    def tearDown(self):
        for k, v in (("XIAOMAN_DEV", self._dev), ("XIAOMAN_CARE", self._care)):
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        super().tearDown()
    def test_defaults(self):
        os.environ.pop("XIAOMAN_DEV", None); os.environ.pop("XIAOMAN_CARE", None)
        self.assertFalse(flags.dev_enabled()); self.assertTrue(flags.care_enabled())   # 开发通道默认关
        os.environ["XIAOMAN_DEV"] = "1"
        self.assertTrue(flags.dev_enabled())
    def test_off(self):
        os.environ["XIAOMAN_DEV"] = "0"; os.environ["XIAOMAN_CARE"] = "0"
        self.assertFalse(flags.dev_enabled()); self.assertFalse(flags.care_enabled())
        self.assertIsNone(care.maybe_schedule("我撑不住了", "s"))
