"""黄金集暴露的回归：说“今天好累”时得知道今天有课，不能回“今天不是没课吗”。"""
from __future__ import annotations
import datetime, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import prompt

class T(TempDbMixin, unittest.TestCase):
    def test_tuesday_evening_knows_classes(self):
        p = prompt.build("今天好累", stage=2, session_id="qq_gold_tue", history=[],
                         now_dt=datetime.datetime(2026, 12, 8, 20, 0))[0][0]["content"]
        self.assertIn("[她的世界]", p)
        self.assertIn("油画材料技法", p); self.assertIn("素描", p)
        self.assertNotIn("今天周二，没课", p)
