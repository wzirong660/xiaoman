"""时间错位：白天写"半夜/还没睡"要纠正；夜里/他主动聊时间时不拦；提示词带时段和间隔。"""
from __future__ import annotations
import datetime
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
from domain import memory


class T(TempDbMixin, unittest.TestCase):
    def test_noon_night_words_rewritten(self):
        now = datetime.datetime(2026, 12, 10, 12, 22)
        with patch.object(ts, "_rewrite", return_value="中午了，吃饭没") :
            out = ts._time_fix([], "看看这个", "大半夜的，你也不睡", now, "deepseek-pro")
        self.assertIn("中午", out)

    def test_night_not_touched(self):
        now = datetime.datetime(2026, 12, 10, 2, 0)
        self.assertEqual(ts._time_fix([], "在吗", "大半夜的，你也不睡", now, "deepseek-pro"), "")

    def test_his_mentions_sleep_not_touched(self):
        now = datetime.datetime(2026, 12, 10, 12, 22)
        self.assertEqual(ts._time_fix([], "我昨晚没睡好", "那今天补一觉", now, "deepseek-pro"), "")

    def test_switch_off(self):
        os.environ["XIAOMAN_TIME_GUARD"] = "0"
        try:
            now = datetime.datetime(2026, 12, 10, 12, 22)
            self.assertEqual(ts._time_fix([], "在吗", "大半夜的", now, "deepseek-pro"), "")
        finally:
            os.environ.pop("XIAOMAN_TIME_GUARD", None)

    def test_sleep_advice_evening_not_rewritten(self):
        # 20:00 对感冒的人说“多喝热水，早点睡”是正常关心，不是“以为现在是半夜”
        now = datetime.datetime(2026, 12, 10, 20, 0)
        out = ts._time_fix([], "我感冒了", "多喝点热的，早点睡", now, "deepseek-pro")
        self.assertEqual(out, "")

    def test_prompt_has_period_and_gap(self):
        from domain.prompt import build
        old = datetime.datetime(2026, 12, 10, 3, 54).timestamp()
        memory.add_message_pair("tg", "晚安", "嗯，睡吧，手冻得不想动")
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE session_id='tg'", (old,))
        db.commit(); db.close()
        msgs, _ = build("在吗", session_id="tg", history=[], stage=2,
                        now_dt=datetime.datetime(2026, 12, 10, 12, 22))
        s = msgs[0]["content"]
        self.assertIn("中午", s)
        self.assertIn("距上一句", s)


if __name__ == "__main__":
    unittest.main()
