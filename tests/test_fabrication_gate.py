"""直出穿帮门禁：干净不动；可疑先带草稿重写；仍可疑退回安全短句；可关。"""
from __future__ import annotations
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts


class T(TempDbMixin, unittest.TestCase):
    def _fab(self, *answers):
        it = iter(answers)
        return patch("domain.humanity.fabrication", side_effect=lambda *a, **k: next(it))

    def test_clean_returns_empty(self):
        with self._fab({"clean": True, "failed": False}):
            self.assertEqual(ts._fabrication_guard([], "在吗", "我在呢", [], "", "deepseek-pro"), {})

    def test_rewrite_when_suspect(self):
        with self._fab({"clean": False, "suspect": ["上次你说的猫"], "failed": False},
                       {"clean": True, "failed": False}), \
             patch.object(ts, "_rewrite", return_value="换个话题") as rw:
            out = ts._fabrication_guard([], "在吗", "上次你说的猫呢", [], "", "deepseek-pro")
        self.assertEqual(out.get("text"), "换个话题")
        rw.assert_called_once()

    def test_blocked_when_still_suspect(self):
        with self._fab({"clean": False, "suspect": ["x"], "failed": False},
                       {"clean": False, "suspect": ["x"], "failed": False}), \
             patch.object(ts, "_rewrite", return_value="还是编的"):
            out = ts._fabrication_guard([], "在吗", "x", [], "", "deepseek-pro")
        self.assertTrue(out.get("blocked"))

    def test_judge_failure_does_not_block(self):
        with self._fab({"clean": None, "failed": True}):
            self.assertEqual(ts._fabrication_guard([], "在吗", "x", [], "", "deepseek-pro"), {})

    def test_switch_off(self):
        os.environ["XIAOMAN_FAB_GUARD"] = "0"
        try:
            with patch("domain.humanity.fabrication") as fab:
                self.assertEqual(ts._fabrication_guard([], "在吗", "x", [], "", "deepseek-pro"), {})
            fab.assert_not_called()
        finally:
            os.environ.pop("XIAOMAN_FAB_GUARD", None)


class TopicPregen(TempDbMixin, unittest.TestCase):
    def _reply(self, env: str):
        import os as _os
        old = _os.environ.get("XIAOMAN_TOPIC_PREGEN")
        if env:
            _os.environ["XIAOMAN_TOPIC_PREGEN"] = env
        try:
            with patch.object(ts, "llm_chat", return_value="我还在画室改画"), \
                 patch.object(ts, "_fabrication_guard", return_value={}):
                return ts.reply("今天好累", history=[], trace=False, session_id=f"tp_{env}", direct=True)
        finally:
            if old is None:
                _os.environ.pop("XIAOMAN_TOPIC_PREGEN", None)
            else:
                _os.environ["XIAOMAN_TOPIC_PREGEN"] = old

    def test_pregeneration_on_skips_topic_fix(self):
        with patch.object(ts, "_topic_fix", side_effect=AssertionError("默认不该再跑事后话题重写")):
            r = self._reply("1")
        self.assertIn("画", r["reply"])

    def test_pregeneration_off_keeps_topic_fix(self):
        with patch.object(ts, "_topic_fix", return_value="食堂的藕汤有点咸"):
            r = self._reply("0")
        self.assertIn("藕汤", r["reply"])


if __name__ == "__main__":
    unittest.main()
