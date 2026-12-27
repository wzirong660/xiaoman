"""关系降温：被嫌“老妈子/管太多”时退半步；不继续叮嘱/辩解；主动与回访先收。"""
from __future__ import annotations
import datetime, sys, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import cooling, prompt
from domain.tasks import add_task, pending_tasks
from application import callbacks
import application.turn_service as ts

SID = "qq_cool_test"

class T(TempDbMixin, unittest.TestCase):
    def tearDown(self):
        try:
            from domain import cooling as c
            c.clear(SID); c.clear("qq_cool_2")
        except Exception:
            pass
        super().tearDown()

    def test_pushback_and_repair(self):
        self.assertTrue(cooling.is_pushback("老是关心我吃法，老妈子来了"))
        self.assertTrue(cooling.is_pushback("别管我"))
        self.assertFalse(cooling.is_pushback("今天吃什么"))
        self.assertTrue(cooling.is_repair("没生气，逗你的"))
        cooling.start(SID, time.time(), "老妈子")
        self.assertTrue(cooling.active(SID))
        cooling.clear(SID)
        self.assertFalse(cooling.active(SID))

    def test_nag_fix(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._nag_fix([], "老妈子来了", "谁让你老不吃饭，下午饿着打游戏手抖了可别怪键盘", "p")
            self.assertEqual(out, "行，我不念了。")
            self.assertEqual(ts._nag_fix([], "今天吃什么", "吃食堂吧，你呢？", "p"), "")
        finally:
            ts._rewrite = old

    def test_prompt_cooling(self):
        cooling.start(SID, time.time(), "老妈子来了")
        p, _ = prompt.build("在吗", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 15, 23, 55))
        t = p[0]["content"]
        self.assertIn("[关系降温]", t); self.assertIn("退半步", t)

    def test_callbacks_suppressed(self):
        cooling.start(SID, time.time(), "老妈子")
        add_task(SID, "initiative", time.time() - 10, {"text": "吃了没，别饿着"})
        self.assertEqual(callbacks.collect_due_tasks(SID), [])
        self.assertEqual(pending_tasks(SID), [])

    def test_reply_sets_cooling(self):
        with patch.object(ts, "llm_chat", return_value="行，我不念了。"):
            ts.reply("老妈子来了", history=[], trace=False, session_id="qq_cool_2", direct=True,
                     now_dt=datetime.datetime(2026, 12, 16, 0, 5))
        self.assertTrue(cooling.active("qq_cool_2"))
