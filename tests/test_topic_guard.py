"""话题锚定：他没提画，就别把话拐到画上。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts


class T(TempDbMixin, unittest.TestCase):
    def test_rewritten_when_painting_offtopic(self):
        replies = iter(["我下午还在改画，眼睛花了", "刚躺下，脑子全是食堂的藕汤"])
        with patch.object(ts, "llm_chat", side_effect=lambda *a, **k: next(replies)):
            r = ts.reply("今天好累", history=[], trace=False, session_id="qq_tg", direct=True)
        self.assertNotIn("画", r["reply"])
        self.assertIn("藕汤", r["reply"])

    def test_kept_when_he_mentions_painting(self):
        with patch.object(ts, "llm_chat", return_value="还在改画，那张静物的形老是不对"):
            r = ts.reply("你今天画得怎么样", history=[], trace=False, session_id="qq_tg2", direct=True)
        self.assertIn("画", r["reply"])

    def test_switch_off(self):
        import os
        os.environ["XIAOMAN_TOPIC_GUARD"] = "0"
        try:
            with patch.object(ts, "llm_chat", return_value="我下午还在改画"):
                r = ts.reply("今天好累", history=[], trace=False, session_id="qq_tg3", direct=True)
            self.assertIn("画", r["reply"])
        finally:
            os.environ.pop("XIAOMAN_TOPIC_GUARD", None)


if __name__ == "__main__":
    unittest.main()
