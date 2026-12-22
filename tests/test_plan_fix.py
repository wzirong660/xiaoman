"""问"今天干嘛"却只回空话时，用今天的具体经历重生成。"""
from __future__ import annotations
import datetime
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory
import application.turn_service as ts


def boom(*a, **k):
    raise AssertionError("direct 不该走审稿")


class T(TempDbMixin, unittest.TestCase):
    def _seed(self, sid):
        memory.set_state("day_plan_day", datetime.date.today().isoformat(), session_id=sid)
        memory.set_state("day_plan", json.dumps({
            "morning": "在油画材料技法课上", "afternoon": "上素描课",
            "evening": "画室改静物第三版", "note": "头像单子草稿又推翻"},
            ensure_ascii=False), session_id=sid)

    def test_generic_reply_regenerates(self):
        self._seed("qq_plan1")
        replies = iter(["上课，画画。", "上午油画材料技法课，下午素描，晚上改静物第三版。"])
        with patch.object(ts, "llm_chat", side_effect=lambda *a, **k: next(replies)), \
             patch.object(ts, "review", side_effect=boom):
            r = ts.reply("今天干嘛了", history=[], trace=False, session_id="qq_plan1", direct=True)
        self.assertIn("油画材料技法", r["reply"])

    def test_specific_reply_untouched(self):
        self._seed("qq_plan2")
        with patch.object(ts, "llm_chat", return_value="上午油画材料技法课，下午素描，晚上改静物。你呢"):
            r = ts.reply("今天干嘛了", history=[], trace=False, session_id="qq_plan2", direct=True)
        self.assertIn("油画材料技法", r["reply"])


if __name__ == "__main__":
    unittest.main()
