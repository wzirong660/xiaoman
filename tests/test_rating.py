"""评价暗号：好/差识别、落盘、pending 安全、拦截分支（不吞真实回复）。"""
from __future__ import annotations
import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interfaces import qq_adapter as ad


class T(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_dir = os.environ.get("XIAOMAN_RATINGS_DIR")
        self._old_pend = os.environ.get("XIAOMAN_RATING_PENDING")
        self._old_count = os.environ.get("XIAOMAN_RATING_COUNT_FILE")
        self._old_enabled = os.environ.get("QQ_RATING_ENABLED")
        os.environ["QQ_RATING_ENABLED"] = "1"      # 老用例测"打开"时的行为；默认关闭另有用例
        os.environ["XIAOMAN_RATINGS_DIR"] = str(Path(self._tmp.name) / "ratings")
        os.environ["XIAOMAN_RATING_PENDING"] = str(Path(self._tmp.name) / "pending.json")
        os.environ["XIAOMAN_RATING_COUNT_FILE"] = str(Path(self._tmp.name) / "count.json")
        ad._rating["count"] = 0
        ad._pending_clear()

    def tearDown(self):
        if self._old_dir is None:
            os.environ.pop("XIAOMAN_RATINGS_DIR", None)
        else:
            os.environ["XIAOMAN_RATINGS_DIR"] = self._old_dir
        if self._old_pend is None:
            os.environ.pop("XIAOMAN_RATING_PENDING", None)
        else:
            os.environ["XIAOMAN_RATING_PENDING"] = self._old_pend
        if self._old_count is None:
            os.environ.pop("XIAOMAN_RATING_COUNT_FILE", None)
        else:
            os.environ["XIAOMAN_RATING_COUNT_FILE"] = self._old_count
        ad._rating["count"] = 0
        ad._pending_clear()
        if self._old_enabled is None:
            os.environ.pop("QQ_RATING_ENABLED", None)
        else:
            os.environ["QQ_RATING_ENABLED"] = self._old_enabled
        self._tmp.cleanup()

    def _ratings(self):
        out = []
        for p in Path(os.environ["XIAOMAN_RATINGS_DIR"]).glob("*.jsonl"):
            out += [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        return out

    def test_rating_off_by_default(self):
        os.environ.pop("QQ_RATING_ENABLED", None)
        self.assertFalse(ad._rating_enabled())
        ad._pending_save({"uid": "7", "request_id": "r", "reply": "在", "his": "在吗", "at": time.time()})
        self.assertEqual(ad._rating_consume("好", 7), ("", None))
        self.assertIsNone(ad._pending_load())
        self.assertFalse(ad._should_ask_rating("今天有点累啊"))
        os.environ["QQ_RATING_ENABLED"] = "1"
        os.environ["QQ_RATING_EVERY"] = "1"
        try:
            self.assertTrue(ad._should_ask_rating("今天有点累啊"))
        finally:
            os.environ.pop("QQ_RATING_EVERY", None)

    def test_verdict(self):
        self.assertEqual(ad._rating_verdict("好"), "good")
        self.assertEqual(ad._rating_verdict("好。"), "good")
        self.assertEqual(ad._rating_verdict("差"), "bad")
        self.assertEqual(ad._rating_verdict("不像"), "bad")
        self.assertEqual(ad._rating_verdict("今天吃什么"), "")
        # P1-7：日常回复不能被当评分吞掉
        for normal in ("行", "好的", "不错", "像", "自然", "一般", "生硬", "假"):
            self.assertEqual(ad._rating_verdict(normal), "", normal)

    def test_record_keeps_context(self):
        ad._rating_record("good", "在，怎么啦", "qq:r1", "在吗", 1000000000)
        rows = self._ratings()
        self.assertEqual(rows[0]["verdict"], "good")
        self.assertEqual(rows[0]["his"], "在吗")
        self.assertEqual(rows[0]["uid"], "1000000000")

    def test_ask_every(self):
        os.environ["QQ_RATING_EVERY"] = "3"
        try:
            self.assertFalse(ad._should_ask_rating("嗯"))
            self.assertFalse(ad._should_ask_rating("今天有点累啊"))
            self.assertFalse(ad._should_ask_rating("今天有点累啊"))
            self.assertTrue(ad._should_ask_rating("今天有点累啊"))
        finally:
            os.environ.pop("QQ_RATING_EVERY", None)

    def test_consume_requires_same_user_and_fresh(self):
        ad._pending_save({"uid": "1", "request_id": "r", "reply": "x", "his": "y", "at": time.time()})
        self.assertEqual(ad._rating_consume("好", 1)[0], "good")
        self.assertEqual(ad._rating_consume("好", 2)[0], "")        # 别人回好不认
        ad._pending_save({"uid": "1", "request_id": "r", "reply": "x", "his": "y",
                          "at": time.time() - 999})
        self.assertEqual(ad._rating_consume("好", 1)[0], "")        # 过期不认
        self.assertIsNone(ad._pending_load())                      # 且清掉

    def test_deliver_intercepts_rating(self):
        ad._pending_save({"uid": "7", "request_id": "qq:1-2", "reply": "在，刚起",
                          "his": "在吗", "at": time.time()})
        sent = []

        async def noop(_mid): return None

        async def fake_send(uid, text):
            sent.append(text); return True, 1

        async def fake_reply(*a, **k):
            raise AssertionError("评分不该进入对话管线")

        batch = {"ids": [1], "texts": ["好"], "images": [], "hints": []}
        with patch.object(ad, "_mark_read", noop), \
             patch.object(ad, "_send", fake_send), \
             patch.object(ad, "_reply", fake_reply):
            asyncio.run(ad._deliver(7, batch))
        self.assertEqual(self._ratings()[0]["verdict"], "good")
        self.assertEqual(sent, ["嗯，记下了。"])
        self.assertIsNone(ad._pending_load())

    def test_normal_message_not_swallowed(self):
        ad._pending_save({"uid": "7", "request_id": "r", "reply": "在", "his": "在吗", "at": time.time()})
        self.assertEqual(ad._rating_consume("今天吃什么", 7)[0], "")


if __name__ == "__main__":
    unittest.main()
