"""direct 直出路径的"半步"检查：答完就关门要重生成一次。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts


def boom(*a, **k):
    raise AssertionError("direct 不应该走审稿/润色")


class T(TempDbMixin, unittest.TestCase):
    def test_dead_end_detection(self):
        self.assertTrue(ts._dead_end("有课。", "明天早上没课吗"))
        self.assertTrue(ts._dead_end("三点半。", "现在几点了"))
        self.assertTrue(ts._dead_end("你管得挺宽。", "晚上三点半了"))
        self.assertFalse(ts._dead_end("有课，下午两点到四点，在画室那边。", "明天有课吗"))  # 够长，带了具体信息
        self.assertTrue(ts._dead_end("有课，下午才有。", "明天有课吗"))        # 还是只答不递话头
        self.assertFalse(ts._dead_end("嗯，我也没睡。你呢？", "我也没睡啊"))   # 有问号
        self.assertTrue(ts._dead_end("还早，不困。", "那还不睡"))             # 只答不递话头
        self.assertFalse(ts._dead_end("嗯，我也没睡。", "我也没睡啊"))            # 有"我"

    def test_direct_regenerates_once(self):
        replies = iter(["有课。", "有课，下午才有。你呢？"])
        with patch.object(ts, "llm_chat", side_effect=lambda *a, **k: next(replies)), \
             patch.object(ts, "review", side_effect=boom), patch.object(ts, "polish", side_effect=boom):
            r = ts.reply("明天早上没课吗", history=[], trace=False, session_id="qq_half1", direct=True)
        self.assertIn("你呢", r["reply"])
        self.assertTrue(r["half_step"]["regenerated"])

    def test_good_reply_not_regenerated(self):
        with patch.object(ts, "llm_chat", return_value="嗯，我也没睡。你咋还醒着？"), \
             patch.object(ts, "review", side_effect=boom):
            r = ts.reply("我也没睡啊", history=[], trace=False, session_id="qq_half2", direct=True)
        self.assertFalse(r["half_step"]["hit"])
        self.assertIn("你咋还醒着", r["reply"])


if __name__ == "__main__":
    unittest.main()
