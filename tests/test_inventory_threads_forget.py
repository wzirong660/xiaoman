"""物品仓库触发词、线程零重叠不注入、事件遗忘过滤。"""
from __future__ import annotations
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory
from domain.world import inventory_block


class Inventory(unittest.TestCase):
    def test_no_false_trigger(self):
        self.assertEqual(inventory_block("还没睡"), "")
        self.assertEqual(inventory_block("你吃饭了没"), "")
        self.assertEqual(inventory_block("在吗"), "")

    def test_real_trigger(self):
        self.assertIn("画布", inventory_block("画布用完了，得买"))
        self.assertIn("钱", inventory_block("这周钱紧"))


class Threads(TempDbMixin, unittest.TestCase):
    def test_zero_overlap_not_injected(self):
        memory.open_thread("s", "头像单子还没交")
        self.assertEqual(memory.thread_context("今天天气不错", "s"), [])

    def test_overlap_injected(self):
        memory.open_thread("s", "周末想去江滩")
        ctx = memory.thread_context("江滩去了吗", "s")
        self.assertTrue(any("江滩" in x["text"] for x in ctx))


class Forgetting(TempDbMixin, unittest.TestCase):
    def test_old_event_filtered(self):
        now = time.time()
        memory.add_event("很久以前的事", kind="日常", source="他说",
                         at=now - 40 * 86400, session_id="s", expires=0)
        memory.add_event("昨天的事", kind="日常", source="他说",
                         at=now - 86400, session_id="s", expires=0)
        got = [e["summary"] for e in memory.recent_events(5, session_id="s")]
        self.assertIn("昨天的事", got)
        self.assertNotIn("很久以前的事", got)

    def test_static_kept(self):
        memory.add_event("她的设定", kind="设定", source="seed", static=1,
                         at=time.time() - 400 * 86400, session_id="s", expires=0)
        got = [e["summary"] for e in memory.recent_events(5, session_id="s")]
        self.assertIn("她的设定", got)


if __name__ == "__main__":
    unittest.main()
