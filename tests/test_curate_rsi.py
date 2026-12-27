"""夜间 curation dry-run：选/留出/拒的规则；不训练、不写库。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import curate_rsi as c

class T(unittest.TestCase):
    def test_known_bad_rejected(self):
        rows = c.curate([{"u": "都快两点了", "a": "在收摊前吃上了，别操心", "at": 1797500000}], [], [])
        self.assertEqual(rows[0]["decision"], "reject"); self.assertIn("known_bad", rows[0]["reason"])
        self.assertIsNone(rows[0]["chosen"]); self.assertIsNotNone(rows[0]["rejected"])

    def test_old_clean_selected(self):
        rows = c.curate([{"u": "早", "a": "早，刚醒。", "at": 1797300000}], [], [])
        self.assertEqual(rows[0]["decision"], "select"); self.assertEqual(rows[0]["split"], "candidate")
        self.assertTrue(rows[0]["selected"]); self.assertIn("rule:older_than_3d", rows[0]["selected_by"])

    def test_recent_holdout(self):
        rows = c.curate([], [{"u": "在干嘛", "a": "刚回宿舍，躺会儿", "at": 1797500000}], [])
        self.assertEqual(rows[0]["decision"], "holdout"); self.assertEqual(rows[0]["split"], "holdout")
        self.assertFalse(rows[0]["selected"])

    def test_style_seed(self):
        rows = c.curate([], [], [{"u": "早", "a": "早，刚醒。"}])
        self.assertEqual(rows[0]["decision"], "select"); self.assertEqual(rows[0]["source"], "style_card")
        self.assertEqual(rows[0]["day"], "seed")

    def test_no_train_side_effects(self):
        # 纯函数：无训练/无 DB/无 LLM；只返回候选行
        rows = c.curate([{"u": "a", "a": "b", "at": 1}], [], [])
        self.assertEqual(len(rows), 1); self.assertIn("chosen", rows[0])



    def test_chat_rating_bad_rejects_and_good_marks(self):
        old = [{"u": "你先忙", "a": "好，你接着赖", "at": 1797300000},
               {"u": "守着我吗", "a": "嗯，守着你。", "at": 1797300000}]
        ratings = [{"u": "你先忙", "a": "好，你接着赖", "verdict": "bad", "day": "2026-12-12"},
                   {"u": "守着我吗", "a": "嗯，守着你。", "verdict": "good", "day": "2026-12-16"}]
        rows = c.curate(old, [], [], ratings)
        by = {(r["chosen"] or r["rejected"])["u"]: r for r in rows}
        self.assertEqual(by["你先忙"]["decision"], "reject")
        self.assertIn("rated_bad", by["你先忙"]["tags"])
        self.assertEqual(by["守着我吗"]["decision"], "select")
        self.assertIn("feedback:good", by["守着我吗"]["selected_by"])
        self.assertGreaterEqual(by["守着我吗"]["confidence"], 0.85)

    def test_chat_rating_good_recent_stays_holdout(self):
        recent = [{"u": "在干嘛", "a": "刚回宿舍", "at": 1797500000}]
        ratings = [{"u": "在干嘛", "a": "刚回宿舍", "verdict": "good", "day": "2026-12-18"}]
        rows = c.curate([], recent, [], ratings)
        self.assertEqual(rows[0]["decision"], "holdout")
        self.assertIn("rated_good", rows[0]["tags"])

if __name__ == "__main__":
    unittest.main()
