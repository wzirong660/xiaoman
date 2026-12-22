"""深话题接 QQ：自动抽立场，只占约35%；仅深话题/stage>=2。"""
from __future__ import annotations
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import turn_service as ts
from domain import memory

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp(); self._old = os.environ.get("XIAOMAN_DEEP"); os.environ["XIAOMAN_DEEP"]="1"
        memory.set_state("relationship_stage","2",session_id="qq_deep")
    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_DEEP",None)
        else: os.environ["XIAOMAN_DEEP"]=self._old
        super().tearDown()
    def test_deep_gets_stance(self):
        r = ts._auto_deep_stance("你觉得钱重要吗", "qq_deep", 2)
        self.assertIn("[深层的她·只占约35%]", r)
    def test_normal_none(self):
        self.assertEqual(ts._auto_deep_stance("今天吃什么", "qq_deep", 2), "")
