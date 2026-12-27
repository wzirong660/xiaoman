"""主动消息重复/提前防护：今天的“煮奶茶”三连、土豆丝双发。"""
import datetime
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain import topics  # noqa: E402


PLAN = {
    "morning": "睡到十点多，起来洗衣服收拾桌子",
    "afternoon": "窝宿舍追剧，顺手把PPT分工催了一圈",
    "evening": "傍晚去江边吹了会儿风，回来煮奶茶",
    "lunch": "十二点半在食堂吃的，吃完回宿舍了",
    "self_pick": "自己煮一锅奶茶配追剧，当今天的小奖励",
    "outing": "江边（傍晚吹风，看人遛狗、放风筝）",
    "events": ["上午洗了一大盆衣服，把桌子清出个角", "下午在群里挨个私聊催PPT分工，总算都认领了", "傍晚去江边看人遛狗放风筝，风有点凉"],
}


class T(unittest.TestCase):
    def test_repeat_terms(self):
        m1 = "洗衣服的时候把桌子清出个角，这会儿煮了锅奶茶，配着剧喝，算今天的小奖励"
        m2 = "刚把奶茶煮好，奶皮厚得能挂勺，配剧喝。"
        m3 = "江边风挺凉，吹完回来煮了锅奶茶，奶皮厚得能挂勺"
        self.assertIn("奶茶", topics.proactive_repeat_terms([m1], m2))
        self.assertTrue(topics.proactive_repeat_terms([m1, m2], m3))
        self.assertEqual(topics.proactive_repeat_terms([m1], "下午把PPT分工催完了，累死。"), [])
        # 12-18 土豆丝双发
        self.assertIn("土豆丝", topics.proactive_repeat_terms(["刚吃完饭，土豆丝还是酸的。"], "食堂土豆丝今天不酸了，我又加了一勺辣"))

    def test_future_plan_terms(self):
        d = "2026-12-20"
        t957 = datetime.datetime.fromisoformat(d + "T09:57")
        t1324 = datetime.datetime.fromisoformat(d + "T13:24")
        t1655 = datetime.datetime.fromisoformat(d + "T16:55")
        self.assertIn("奶茶", topics.future_plan_terms(PLAN, t957, draft="洗衣服的时候把桌子清出个角，这会儿煮了锅奶茶"))
        self.assertIn("奶茶", topics.future_plan_terms(PLAN, t1324, draft="刚把奶茶煮好，奶皮厚得能挂勺"))
        self.assertEqual(topics.future_plan_terms(PLAN, t1655, draft="江边风挺凉，吹完回来煮了锅奶茶，奶皮厚得能挂勺"), [])
        # 09:57 还没到傍晚，江边/奶茶都算未来
        fut = topics.future_plan_terms(PLAN, t957)
        self.assertIn("奶茶", fut); self.assertIn("江边", fut); self.assertIn("食堂", fut)

    def test_variety_mentions_time_and_said(self):
        v = topics.proactive_variety(["刚把奶茶煮好，奶皮厚得能挂勺"], PLAN, now=datetime.datetime.fromisoformat("2026-12-20T16:55"))
        self.assertIn("奶茶", v); self.assertIn("不许", v)
        v2 = topics.proactive_variety([], PLAN, now=datetime.datetime.fromisoformat("2026-12-20T13:24"))
        self.assertIn("还没到", v2); self.assertIn("奶茶", v2)

    def test_no_false_future_after_evening(self):
        self.assertEqual(topics.future_plan_terms(PLAN, datetime.datetime.fromisoformat("2026-12-20T20:00")), [])


if __name__ == "__main__":
    unittest.main()
