"""她的世界：课表是从日期算出来的事实，不是模型现编。"""
from __future__ import annotations
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import world


class T(unittest.TestCase):
    def test_classes_monday(self):
        # 2026-12-07 是周一
        mon = datetime.datetime(2026, 12, 7, 10, 0)
        self.assertIn("素描", "".join(x[0] for x in world.classes(mon)))
        block = world.today_block(mon)
        self.assertIn("周", block)
        self.assertIn("在上", block)

    def test_weekend_no_class(self):
        sat = datetime.datetime(2026, 12, 12, 10, 0)
        self.assertEqual(world.classes(sat), [])
        self.assertIn("没课", world.today_block(sat))

    def test_opinions_matched(self):
        self.assertTrue(world.opinions_block("我最近钱不够花"))
        self.assertEqual(world.opinions_block("今天天气怎么样"), "")

    def test_sleep_times(self):
        bed, wake = world.sleep_times()
        self.assertRegex(bed, r"^\d{1,2}:\d{2}$")
        self.assertRegex(wake, r"^\d{1,2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()
