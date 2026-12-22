"""口语问法 -> 事实触发词：第一人称扩词能召回；无关问题不硬塞。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        memory.add_his_fact("他在昆明，云南艺术学院油画系大二，独居。", session_id="qq_r")
        memory.add_his_fact("他常熬夜；缺觉的时候容易觉得自己很差。", session_id="qq_r")
    def test_major_paraphrase(self):
        got = memory.retrieve("我学什么专业", stage=2, session_id="qq_r", limit=3)
        self.assertTrue(any("油画" in f["summary"] for f in got))
    def test_stay_up_paraphrase(self):
        got = memory.retrieve("我是不是又熬夜了", stage=2, session_id="qq_r", limit=3)
        self.assertTrue(any("熬夜" in f["summary"] for f in got))
    def test_negative(self):
        got = memory.retrieve("我手机没电了", stage=2, session_id="qq_r", limit=3)
        self.assertFalse(any(f.get("kind") == "his_fact" for f in got))
