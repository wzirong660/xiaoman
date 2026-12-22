"""短回答归位：上一句问“啥馅”，他回“肉”=肉馅；不能接成“炖肉/另一道菜”，也不能编习俗。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import invariants as inv
from application import turn_service as ts

NOW = "2026-12-22T13:02:24"
CTX = [{"role": "assistant", "content": "冬至啊，那得吃饺子。你啥馅的"}, {"role": "user", "content": "肉"}]


def base(**kw):
    d = {"now": NOW, "hour": 13.03, "class": None, "activity": "在食堂吃饭", "meal_hint": "", "recent_outbounds": [],
         "recent_proactive": [], "context": CTX, "day_plan": {}, "her_action": {}, "degraded": []}
    d.update(kw); return d


class T(TempDbMixin, unittest.TestCase):
    def test_stew_drift_blocked(self):
        vs = inv.check("那挺好，热乎的。你们冬至还炖肉啊，我们这就认饺子", base(), his="肉", context=CTX, kind="reply")
        self.assertIn("short_answer", {x["code"] for x in vs})
        self.assertTrue(inv.blocking(vs))

    def test_grounded_answers_pass(self):
        for text in ("啥肉啊？", "肉馅的啊，那挺香。", "猪肉白菜的？"):
            vs = inv.check(text, base(), his="肉", context=CTX, kind="reply")
            self.assertNotIn("short_answer", {x["code"] for x in vs}, text)

    def test_invariant_fix_records_final_not_stale(self):
        with patch.object(ts, "_rewrite", return_value="啥肉啊？"):
            out, info = ts._invariant_fix([], "肉", "那挺好，热乎的。你们冬至还炖肉啊，我们这就认饺子",
                                          "qq_short", None, "deepseek", "daily", "r-short", history=CTX)
        self.assertEqual(out, "啥肉啊？")
        self.assertEqual(info.get("action"), "rewritten")
        self.assertNotIn("short_answer", {x["code"] for x in info.get("violations", [])})
        self.assertIn("short_answer", {x["code"] for x in info.get("initial_violations", [])})


if __name__ == "__main__":
    unittest.main()
