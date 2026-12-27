"""连续性：提示词有"忙/离开说明"；隔久时加强。"""
from __future__ import annotations
import datetime, os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.prompt import build
from domain import memory

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp(); self._old = os.environ.pop("XIAOMAN_CONTINUITY", None)
    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_CONTINUITY", None)
        else: os.environ["XIAOMAN_CONTINUITY"] = self._old
        super().tearDown()
    def test_block(self):
        s, _ = build("在吗", stage=2)
        self.assertIn("[连续性]", s[0]["content"])
    def test_gap(self):
        memory.add_message_pair("qq_c", "早", "早啊")
        db = memory._db(); db.execute("UPDATE messages SET at=? WHERE session_id='qq_c'",
                                       ((datetime.datetime.now()-datetime.timedelta(hours=4)).timestamp(),))
        db.commit(); db.close()
        s, _ = build("在吗", stage=2, session_id="qq_c")
        self.assertIn("[连续性·断档]", s[0]["content"])
    def test_off(self):
        os.environ["XIAOMAN_CONTINUITY"] = "0"
        s, _ = build("在吗", stage=2)
        self.assertNotIn("[连续性]", s[0]["content"])
