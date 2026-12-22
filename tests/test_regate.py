"""Qwen P0-2：backchannel/continuation 采纳的改写必须重新过安全闸。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts


class T(TempDbMixin, unittest.TestCase):
    def test_backchannel_rewrite_is_regated(self):
        with patch.object(ts, "llm_chat", return_value="嗯，我在。"), \
             patch.object(ts, "_backchannel_fix", return_value="那我下去找你啊"), \
             patch.object(ts, "_continuation_fix", return_value=""), \
             patch.object(ts, "review", side_effect=AssertionError("direct 不该走审稿")):
            r = ts.reply("在吗", history=[], trace=False, session_id="qq_regate", direct=True)
        self.assertNotIn("下去找", r["reply"])
        self.assertTrue(r["review"]["gate"].get("blocked"), r["review"]["gate"])

    def test_continuation_rewrite_is_regated(self):
        with patch.object(ts, "llm_chat", return_value="嗯，我在。"), \
             patch.object(ts, "_backchannel_fix", return_value=""), \
             patch.object(ts, "_continuation_fix", return_value="那我下去找你啊"), \
             patch.object(ts, "review", side_effect=AssertionError("direct 不该走审稿")):
            r = ts.reply("在吗", history=[], trace=False, session_id="qq_regate2", direct=True)
        self.assertNotIn("下去找", r["reply"])
        self.assertTrue(r["review"]["gate"].get("blocked"), r["review"]["gate"])


if __name__ == "__main__":
    unittest.main()
