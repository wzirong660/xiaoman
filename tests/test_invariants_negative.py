"""Qwen 审阅 P1-1/P1-2/P1-3：误伤负例（must-not-fire）与边界正例。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from application import invariants as inv

NOW = "2026-12-21T15:00:00"


def base(**kw):
    d = {"now": NOW, "hour": 15.0, "class": None, "activity": "在宿舍", "meal_hint": "", "recent_outbounds": [],
         "recent_proactive": [], "context": [], "day_plan": {}, "her_action": {}, "degraded": []}
    d.update(kw); return d


class T(unittest.TestCase):
    def test_afternoon_evening_claim_not_blocked_without_meal_context(self):
        self.assertEqual(inv.blocking(inv.check("还行，晚上应该能空点。", base(), his="今天画室人多吗", kind="reply")), [])

    def test_in_class_studio_is_allowed(self):
        r = base(now="2026-12-21T09:40:00", hour=9.67, **{"class": {"name": "素描"}, "activity": "上午素描课"})
        self.assertEqual([x for x in inv.check("在画室改静物呢。", r, his="在干嘛", kind="reply") if x["code"] == "class_place"], [])
        self.assertTrue([x for x in inv.check("我刚回宿舍了", r, his="在干嘛", kind="reply") if x["code"] == "class_place"])

    def test_old_topic_outside_window_not_blocked(self):
        import datetime
        old = datetime.datetime.fromisoformat(NOW).timestamp() - 20 * 3600
        r = base(recent_outbounds=[{"content": "食堂人好多", "at": old}])
        self.assertEqual(inv.blocking(inv.check("刚出来，食堂排队排到门口。", r, his="下课了吗", kind="reply")), [])

    def test_single_topic_only_warns(self):
        import datetime
        recent = datetime.datetime.fromisoformat(NOW).timestamp() - 3600
        r = base(recent_outbounds=[{"content": "食堂人好多", "at": recent}])
        vs = inv.check("刚出来，食堂排队排到门口。", r, his="下课了吗", kind="reply")
        self.assertEqual(inv.blocking(vs), [])
        self.assertTrue(any(x["code"] == "repeat_recent" and x["severity"] == "warn" for x in vs))

    def test_noon_meal_caught(self):
        r = base(now="2026-12-21T17:30:00", hour=17.5, **{"class": None, "activity": "在宿舍"})
        self.assertIn("time_meal", {x["code"] for x in inv.check("泡面啊，你今晚就吃这个？", r, his="中午吃的泡面", kind="reply")})

    def test_boundary_care_not_blocked(self):
        self.assertEqual([x for x in inv.check("你应该多穿点，外面冷。", base(), his="好冷", kind="reply") if x["code"] == "boundary"], [])
        self.assertTrue([x for x in inv.check("你应该跟他分手。", base(), his="我该分手吗", kind="reply") if x["code"] == "boundary"])

    def test_degraded_class_skips_class_place(self):
        r = base(now="2026-12-21T09:40:00", hour=9.67, **{"class": None, "activity": "上午", "degraded": ["class"]})
        self.assertEqual([x for x in inv.check("正在上课呢。", r, his="在干嘛", kind="reply") if x["code"] == "class_place"], [])


if __name__ == "__main__":
    unittest.main()
