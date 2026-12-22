"""案例库：被审稿/闸门改过的轮次要留原稿和终稿，且不能影响正常回复。"""
from __future__ import annotations
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._cases_tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("XIAOMAN_CASES_DIR")
        os.environ["XIAOMAN_CASES_DIR"] = self._cases_tmp.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_CASES_DIR", None)
        else:
            os.environ["XIAOMAN_CASES_DIR"] = self._old
        self._cases_tmp.cleanup()
        super().tearDown()

    def _cases(self):
        files = list(Path(self._cases_tmp.name).glob("*.jsonl"))
        if not files:
            return []
        return [json.loads(x) for x in files[0].read_text(encoding="utf-8").splitlines() if x.strip()]

    def test_gate_blocked_writes_case(self):
        # direct 模式：模型输出带"我下去"（位置类），出站闸门会拦，案例要落盘
        with patch.object(ts, "llm_chat", return_value="我下去找你。"):
            r = ts.reply("在吗", history=[], trace=False, session_id="qq_t", direct=True)
        self.assertTrue((r.get("review") or {}).get("gate", {}).get("blocked"))
        rows = self._cases()
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["gate"]["blocked"])
        self.assertIn("我下去", rows[0]["raw"])          # 原稿保留
        self.assertNotIn("我下去", rows[0]["out"])       # 终稿被换成安全句

    def test_clean_turn_writes_nothing(self):
        with patch.object(ts, "llm_chat", return_value="嗯。"), \
             patch.object(ts, "review", return_value={"pass": True, "issues": [], "failed": False}):
            ts.reply("在吗", history=[], trace=False, session_id="s")
        self.assertEqual(self._cases(), [])


if __name__ == "__main__":
    unittest.main()
