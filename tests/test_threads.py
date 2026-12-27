"""没说完的事：建线程、去重、按话题挑、过期归档；遗忘曲线公式。"""
from __future__ import annotations
import time
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory
from domain.forgetting import retention, should_forget


class T(TempDbMixin, unittest.TestCase):
    def test_open_and_dedupe(self):
        a = memory.open_thread("s", "他说周末想去江滩")
        b = memory.open_thread("s", "他说周末想去江滩")
        self.assertEqual(a, b)                       # 同文不重复建
        rows = memory.open_threads("s")
        self.assertEqual(len(rows), 1)
        self.assertGreaterEqual(rows[0]["refs"], 1)

    def test_context_by_keyword(self):
        memory.open_thread("s", "头像单子还没交")
        memory.open_thread("s", "周末想去江滩")
        ctx = memory.thread_context("江滩那个事你还去吗", "s")
        self.assertTrue(any("江滩" in x["text"] for x in ctx))
        # 冷却：紧接着再问，不重复注入
        self.assertEqual(memory.thread_context("江滩那个事你还去吗", "s"), [])

    def test_close_and_prune(self):
        tid = memory.open_thread("s", "画布要买")
        self.assertTrue(memory.close_thread(tid, "s"))
        self.assertEqual(memory.open_threads("s"), [])
        memory.open_thread("s", "老线程")
        # 手动把 updated_at 改到 30 天前再 prune
        db = memory._db()
        db.execute("UPDATE threads SET updated_at=? WHERE session_id='s'", (time.time() - 30 * 86400,))
        db.commit(); db.close()
        self.assertEqual(memory.prune_threads("s", days=14), 1)
        self.assertEqual(memory.open_threads("s"), [])

    def test_old_thread_not_injected(self):
        memory.open_thread("s", "周末想去江滩")
        db = memory._db()
        db.execute("UPDATE threads SET updated_at=? WHERE session_id='s'", (time.time() - 7 * 3600,))
        db.commit(); db.close()
        self.assertEqual(memory.thread_context("江滩那个事你还去吗", "s"), [])
        self.assertEqual(memory.prune_threads("s", hours=6), 1)
        self.assertEqual(memory.open_threads("s"), [])

    def test_forgetting_curve(self):
        self.assertAlmostEqual(retention(0), 1.0)
        self.assertLess(retention(7), retention(1))
        self.assertTrue(should_forget(60))
        self.assertFalse(should_forget(1))


if __name__ == "__main__":
    unittest.main()
