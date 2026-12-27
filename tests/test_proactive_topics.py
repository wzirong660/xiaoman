"""主动消息别天天画画：主题识别、画画冷却、非画画素材、轮换提示。"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import topics as t

PLAN = {"afternoon": "在画室用最后一张画布改静物", "evening": "回宿舍给年糕挑猫条，给家里打电话",
        "self_pick": "今天想歇着，随便追剧", "note": "给年糕下单猫条时多买了一包",
        "campus": "小组PPT群里催分工没人回", "events": ["下午改了静物第四版", "晚上给年糕挑猫条"]}
LIFE = {"2026-12-16": "上午陈老师说我背景脏，晚上又去画室压完", "2026-12-17": "素描课又改形体，晚上在画室改到十点",
        "2026-12-18": "静物课被点罐子透视，晚上改静物到收工"}


class T(unittest.TestCase):
    def test_paint_detection_and_cooldown(self):
        self.assertTrue(t.is_paint("画室里改到一半，笔就搁那了"))
        self.assertTrue(t.is_paint("今天把静物又改了一版"))
        self.assertFalse(t.is_paint("食堂土豆丝今天不酸了"))
        self.assertEqual(t.topic("今天把静物又改了一版"), "paint")
        self.assertEqual(t.topic("食堂土豆丝太酸"), "food")
        self.assertTrue(t.is_studio_paint("晚上又去画室压完"))
        self.assertFalse(t.is_studio_paint("素描课又改形体，社团例会"))   # 只有美术课，不算课外画
        self.assertTrue(t.paint_cooldown(LIFE, "2026-12-19"))          # 近 3 天课外都在画
        self.assertFalse(t.paint_cooldown({"2026-12-17": "素描课，社团例会", "2026-12-18": "静物课，回宿舍追剧"}, "2026-12-19"))
        self.assertFalse(t.paint_cooldown({}, "2026-12-19"))

    def test_nonpaint_candidates_filters_paint(self):
        c = t.nonpaint_candidates(PLAN)
        joined = "；".join(c)
        self.assertIn("年糕挑猫条", joined); self.assertIn("追剧", joined); self.assertIn("小组PPT", joined)
        self.assertNotIn("画室", joined); self.assertNotIn("静物", joined)
        self.assertEqual(len(c), len(set(c)))

    def test_variety_forces_switch_after_paint(self):
        recent = ["画室里改到一半，笔就搁那了", "今天把静物又改了一版"]
        block = t.proactive_variety(recent, PLAN)
        self.assertIn("完全不画画", block); self.assertIn("年糕挑猫条", block)
        self.assertTrue(t.proactive_needs_nonpaint(recent, "今天又去画室改了静物"))
        self.assertFalse(t.proactive_needs_nonpaint(recent, "晚上给年糕挑猫条，手一滑多买了一包"))
        self.assertFalse(t.proactive_needs_nonpaint(["食堂土豆丝"], "今天又去画室改了静物"))
        self.assertIn("非画画", t.paint_switch_nudge(recent, PLAN))


if __name__ == "__main__":
    unittest.main()
