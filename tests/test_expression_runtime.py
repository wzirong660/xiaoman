"""黑箱常开：状态持久化、模式选择；默认关闭。"""
from __future__ import annotations
import json, os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import turn_service as ts
from domain import expression, memory

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp(); self._old = os.environ.get("XIAOMAN_EXPRESSION_AUTO")
        os.environ["XIAOMAN_EXPRESSION_AUTO"] = "1"
        memory.set_state("relationship_stage", "2", session_id="qq_x")
    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_EXPRESSION_AUTO", None)
        else: os.environ["XIAOMAN_EXPRESSION_AUTO"] = self._old
        super().tearDown()
    def test_hidden_persists(self):
        m1 = ts._auto_expression_mode("别烦我，随便你", "qq_x")
        self.assertIn(m1, expression.MODES)
        h = json.loads(memory.get_state("qq_x").get("expression_hidden") or "{}")
        self.assertGreater(h.get("hurt", 0), 0)
        m2 = ts._auto_expression_mode("我好想你", "qq_x")
        self.assertIn(m2, expression.MODES)
