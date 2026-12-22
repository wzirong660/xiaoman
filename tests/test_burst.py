"""连发：偶尔把一句拆成两条，像人在打字。"""
from __future__ import annotations
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interfaces.qq_adapter import _bubbles


class T(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.get("QQ_BURST_PROB")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("QQ_BURST_PROB", None)
        else:
            os.environ["QQ_BURST_PROB"] = self._old

    def test_burst_when_enabled(self):
        os.environ["QQ_BURST_PROB"] = "1"
        parts = _bubbles("刚起，眯着眼看课表。你呢，怎么还没睡")
        self.assertEqual(len(parts), 2)
        self.assertFalse(parts[0].endswith("。"))
        self.assertFalse(parts[0].endswith("，"))

    def test_no_burst_when_disabled(self):
        os.environ["QQ_BURST_PROB"] = "0"
        self.assertEqual(len(_bubbles("刚起，眯着眼看课表。你呢，怎么还没睡")), 1)

    def test_short_stays_single(self):
        os.environ["QQ_BURST_PROB"] = "1"
        self.assertEqual(_bubbles("嗯"), ["嗯"])

    def test_multiline_kept(self):
        os.environ["QQ_BURST_PROB"] = "0"
        self.assertEqual(_bubbles("嗯\n我也没睡\n你咋还不睡"), ["嗯", "我也没睡", "你咋还不睡"])


if __name__ == "__main__":
    unittest.main()


class PunctuationTidy(unittest.TestCase):
    def test_no_trailing_comma_when_split(self):
        import os
        old = os.environ.get("QQ_BURST_PROB")
        os.environ["QQ_BURST_PROB"] = "1"
        try:
            parts = _bubbles("刚起，手机膜边角翘了，正抠着玩")
            self.assertEqual(parts, ["刚起，手机膜边角翘了", "正抠着玩"])
        finally:
            if old is None: os.environ.pop("QQ_BURST_PROB", None)
            else: os.environ["QQ_BURST_PROB"] = old

    def test_single_drops_final_period(self):
        import os
        old = os.environ.get("QQ_BURST_PROB")
        os.environ["QQ_BURST_PROB"] = "0"
        try:
            self.assertEqual(_bubbles("回来啦。"), ["回来啦"])
        finally:
            if old is None: os.environ.pop("QQ_BURST_PROB", None)
            else: os.environ["QQ_BURST_PROB"] = old
