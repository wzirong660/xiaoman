"""每日抽样脚本：按天取消息、配对、渲染。"""
from __future__ import annotations
import datetime
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
sys.path.insert(0, str(R / "scripts"))
from _tmpdb import TempDbMixin
from domain import memory
import daily_sample


class T(TempDbMixin, unittest.TestCase):
    def test_collect_and_render(self):
        today = datetime.date.today().isoformat()
        memory.add_message_pair("qq_1", "在吗", "在的。", request_id="r1")
        memory.add_message_pair("qq_1", "今天好累", "怎么个累法。", request_id="r2")
        d = daily_sample.collect(today, memory.DB)
        self.assertEqual(d["summary"]["pairs"], 2)
        self.assertEqual(d["summary"]["his"], 2)
        self.assertEqual(d["summary"]["her"], 2)
        self.assertIn("在的。", d["rows"][0]["reply"])
        md = daily_sample.render(d)
        self.assertIn(f"# 每日抽样 · {today}", md)
        self.assertIn("| 时间 | 他说 | 她回 | 字 | 审稿 | 分 |", md)
        self.assertIn("在吗", md)

    def test_empty_day(self):
        d = daily_sample.collect("2020-01-01", memory.DB)
        self.assertEqual(d["rows"], [])
        self.assertIn("今天没有对话", daily_sample.render(d))

    def test_cell_escapes_pipes(self):
        self.assertEqual(daily_sample._cell("a|b\nc"), "a｜b / c")


if __name__ == "__main__":
    unittest.main()
