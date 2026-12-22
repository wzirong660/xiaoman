"""_rewrite 失败不能静默：异常/清洗清空都要记日志，并能在 half 里计数。"""
from __future__ import annotations
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import application.turn_service as ts

class T(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.get("XIAOMAN_REWRITE_LOG")
        self._td = tempfile.TemporaryDirectory()
        os.environ["XIAOMAN_REWRITE_LOG"] = str(Path(self._td.name) / "rewrite.jsonl")
        ts._reset_rewrite_failures()
    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_REWRITE_LOG", None)
        else: os.environ["XIAOMAN_REWRITE_LOG"] = self._old
        ts._reset_rewrite_failures(); self._td.cleanup()
    def test_exception(self):
        old = ts.llm_chat
        def boom(*a, **k): raise RuntimeError("provider down")
        ts.llm_chat = boom
        try:
            self.assertEqual(ts._rewrite([], "原句", "nudge", "p"), "")
            fails = ts._take_rewrite_failures()
            self.assertEqual(fails[0]["reason"], "exception")
            self.assertTrue(Path(os.environ["XIAOMAN_REWRITE_LOG"]).exists())
        finally:
            ts.llm_chat = old
    def test_sanitized_empty(self):
        old = ts.llm_chat
        ts.llm_chat = lambda *a, **k: "（动作描写）"
        try:
            self.assertEqual(ts._rewrite([], "原句", "nudge", "p"), "")
            fails = ts._take_rewrite_failures()
            self.assertTrue(fails); self.assertEqual(fails[0]["reason"], "sanitized_empty")
        finally:
            ts.llm_chat = old
