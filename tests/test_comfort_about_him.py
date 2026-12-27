"""安抚只在他“说自己”难受时触发；问她的句子别抢着安慰。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts


class T(TempDbMixin, unittest.TestCase):
    def test_about_him(self):
        self.assertTrue(ts._his_feeling("我难受"))
        self.assertTrue(ts._his_feeling("今天好累"))
        self.assertTrue(ts._his_feeling("我有点烦"))
        self.assertTrue(ts._his_feeling("委屈死了"))

    def test_about_her_not_comfort(self):
        self.assertFalse(ts._his_feeling("是不是画烦了"))
        self.assertFalse(ts._his_feeling("你烦不烦"))
        self.assertFalse(ts._his_feeling("你是不是生我气了"))
        self.assertFalse(ts._his_feeling("你最近累吗"))

    def test_reply_already_comfort(self):
        self.assertFalse(ts._need_comfort("我难受", "我在，怎么了"))
        self.assertTrue(ts._need_comfort("我难受", "怎么了"))


if __name__ == "__main__":
    unittest.main()


class AssumeGuard(TempDbMixin, unittest.TestCase):
    def test_rewrites_unfounded_assumption(self):
        import application.turn_service as ts
        from unittest.mock import patch
        replies = iter(["想让你先说说今天怎么不开心了", "想听你说点别的"])
        with patch.object(ts, "llm_chat", side_effect=lambda *a, **k: next(replies)):
            r = ts.reply("那你想干嘛", history=[], trace=False, session_id="qq_as", direct=True)
        self.assertNotIn("不开心", r["reply"])

    def test_keeps_when_he_is_upset(self):
        import application.turn_service as ts
        from unittest.mock import patch
        with patch.object(ts, "llm_chat", return_value="你难受我知道"), \
             patch.object(ts, "_fabrication_guard", return_value={}):
            r = ts.reply("我难受", history=[], trace=False, session_id="qq_as2", direct=True)
        self.assertIn("难受", r["reply"])
