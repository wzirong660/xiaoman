"""12-21 V3 事故回归：上课日写成睡懒觉/刚睡醒、回复重播主动事件、重复“早”、stale her_action。"""
from __future__ import annotations
import datetime, json, sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
from domain import prompt
from domain.memory import get_state, set_state, add_message
from scripts import dayplan

D = datetime.datetime
SID = "qq_today_test"


class T(TempDbMixin, unittest.TestCase):
    def test_classes_override_sleep_plan(self):
        plan = {"morning": "睡到自然醒，在宿舍慢慢收拾", "afternoon": "在宿舍整理自己的东西，或者追会儿剧",
                "evening": "收小组PPT稿", "events": ["中午食堂排队"]}
        out = dayplan._ensure_classes(plan, "2026-12-21")
        self.assertIn("素描", out["morning"]); self.assertIn("中外美术史", out["afternoon"])
        self.assertIn("上午素描课", out["events"]); self.assertIn("下午中外美术史课", out["events"])
        self.assertLess(out["events"].index("上午素描课"), out["events"].index("下午中外美术史课"))
        # 冷却不能把上课日早上的素描课换成“睡到自然醒”
        old = dayplan._cool_for; dayplan._cool_for = lambda *a, **k: True
        try:
            p2 = {"morning": "上午素描课，老师讲结构", "afternoon": "下午中外美术史", "evening": "回宿舍",
                  "events": ["上午素描课"]}
            c = dayplan._cool_fix(p2, "2026-12-21", SID)
            self.assertIn("素描", c["morning"]); self.assertIn("中外美术史", c["afternoon"])
        finally:
            dayplan._cool_for = old

    def test_now_activity_uses_class_not_sleep(self):
        cur = {"day_plan_day": "2026-12-21", "day_plan": json.dumps(
            {"morning": "睡到自然醒，在宿舍慢慢收拾", "afternoon": "在宿舍追剧"}, ensure_ascii=False)}
        self.assertIn("素描", prompt._day_activity(cur, D(2026, 12, 21, 9, 40)))
        self.assertIn("中外美术史", prompt._day_activity(cur, D(2026, 12, 21, 14, 30)))

    def test_proactive_sleep_during_class_rejected(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._class_fix([], "", "刚睡醒，室友的闹钟响了三遍都没人动，只有我爬起来把窗帘拉开。",
                                D(2026, 12, 21, 9, 39), "p", proactive=True)
            self.assertEqual(out, "")                     # 改不好就不发，别发“上课时间刚睡醒”
        finally:
            ts._rewrite = old
        ts._rewrite = lambda *a, **k: "上午素描课，老师正讲结构，我手都画僵了"
        try:
            out = ts._class_fix([], "", "刚睡醒，室友的闹钟响了三遍都没人动，只有我爬起来把窗帘拉开。",
                                D(2026, 12, 21, 9, 39), "p", proactive=True)
            self.assertIn("素描", out); self.assertNotIn("睡醒", out)
        finally:
            ts._rewrite = old

    def test_reply_does_not_replay_proactive_and_greeting(self):
        # 09:39 主动说了窗帘/室友；09:40 他只打招呼 → 不能重播，改不好就最小“早。”
        add_message(SID, "user", "早小满", request_id="r0")
        add_message(SID, "assistant", "早。刚把窗帘拉开，室友还都埋被子里", request_id="r0")
        now = datetime.datetime.now()
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._repeat_recent_fix([], "早小满", "早。刚把窗帘拉开，室友还都埋被子里", SID, now, "p")
            self.assertEqual(out, "早。")
        finally:
            ts._rewrite = old
        ts._rewrite = lambda *a, **k: "早，醒啦。"
        try:
            out = ts._repeat_recent_fix([], "早小满", "早。刚把窗帘拉开，室友还都埋被子里", SID, now, "p")
            self.assertEqual(out, "早，醒啦。")
        finally:
            ts._rewrite = old

    def test_reply_strips_repeated_greeting(self):
        add_message(SID, "assistant", "早。刚把窗帘拉开，室友还都埋被子里", request_id="r1")
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._repeat_recent_fix([], "今天什么课", "早。上午素描，正画着呢", SID, datetime.datetime.now(), "p")
            self.assertEqual(out, "上午素描，正画着呢")
        finally:
            ts._rewrite = old

    def test_stale_her_action_expires(self):
        # 用固定 at（不跟当前 clock 走）：否则跑在 12-24 时 at 会落到 12-21，固定 now 只剩 2.8h，12h 阈值不触发；测试会按日期时好时坏
        old_at = datetime.datetime(2026, 12, 20, 20, 0).timestamp()
        set_state("her_action", json.dumps({"kind": "dorm", "label": "回宿舍", "ttl": 30, "at": old_at, "text": "回宿舍"}), session_id=SID)
        ts._expire_her_action(SID, datetime.datetime(2026, 12, 21, 9, 40))
        self.assertEqual(get_state(SID).get("her_action") or "", "")


if __name__ == "__main__":
    unittest.main()
