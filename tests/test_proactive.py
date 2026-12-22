"""主动消息硬规则：不提缺席/未回/关系持续性（愧疚制造）。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import application.turn_service as ts


class T(unittest.TestCase):
    def test_guilt_rejected(self):
        for t in ("你两天没来了", "好久没跟你说话", "你是不是不想理我了", "等你回我", "还知道回来",
                  "你消失了", "怎么不理人", "想你了，你都不来", "我还以为你把我删了"):
            self.assertFalse(ts._proactive_ok(t), t)

    def test_normal_passes(self):
        for t in ("刚在画室看到一只猫", "今天食堂的藕汤不错", "外面下雨了"):
            self.assertTrue(ts._proactive_ok(t), t)


if __name__ == "__main__":
    unittest.main()
