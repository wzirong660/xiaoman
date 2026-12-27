"""情绪场景：只问不接住要重生成；已经给了确定感的不动。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts


def boom(*a, **k):
    raise AssertionError("direct 不该走审稿")


class T(TempDbMixin, unittest.TestCase):
    def test_detection(self):
        self.assertTrue(ts._need_comfort("我是不是很失败", "嗯？怎么突然这么说。"))
        self.assertFalse(ts._need_comfort("我是不是很失败", "没有，你不是。我在呢"))
        self.assertFalse(ts._need_comfort("今天吃什么", "吃食堂吧"))

    def test_vulnerable_message_regenerates(self):
        replies = iter(["嗯？怎么突然这么说。", "没有，你不是。这会儿别给自己下结论。"])
        with patch.object(ts, "llm_chat", side_effect=lambda *a, **k: next(replies)), \
             patch.object(ts, "review", side_effect=boom):
            r = ts.reply("我是不是很失败", history=[], trace=False,
                         session_id="qq_comfort", direct=True)
        self.assertIn("你不是", r["reply"])

    def test_plain_message_untouched(self):
        with patch.object(ts, "llm_chat", return_value="吃食堂吧，你呢？"):
            r = ts.reply("今天吃什么", history=[], trace=False,
                         session_id="qq_comfort2", direct=True)
        self.assertEqual(r["reply"], "吃食堂吧，你呢？")


if __name__ == "__main__":
    unittest.main()
