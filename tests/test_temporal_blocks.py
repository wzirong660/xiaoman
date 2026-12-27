"""今天质量复盘：未来日程不能提前进提示词；7:40 不能说九点多起；主动不许“手机震才看见你”。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory, prompt
import application.turn_service as ts

SID = "qq_temporal_test"
PLAN = {"morning": "油画静物课，被陈老师挑刺", "afternoon": "当代艺术概述，小组分工",
        "evening": "画室改静物背景，顺手勾头像草稿",
        "campus": "当代艺术概述课上，她在群里催小组分工，终于有人回了",
        "self_pick": "在江滩坐着看人遛狗，什么都不想",
        "outing": "傍晚去江滩看日落，回来路上买了袋橘子",
        "future": "画室碰到学长，随口问了考研什么时候开始准备",
        "note": "中午在食堂被阿禾拉住拼奶茶", "mood": "老师挑刺有点闷，但奶茶甜了一下",
        "events": ["上午油画课陈老师当场指出静物背景脏", "下午小组终于定了PPT分工", "晚上在画室把静物背景重压了一遍"]}

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps(PLAN, ensure_ascii=False), session_id=SID)

    def test_blocks_by_time(self):
        def text(h, m):
            return prompt.build("在干嘛", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, h, m))[0][0]["content"]
        t740 = text(7, 40); t1053 = text(10, 53); t1539 = text(15, 39); t1900 = text(19, 0)
        for t in (t740, t1053):
            self.assertNotIn("[她今天校园里的事", t)
            self.assertNotIn("[她今天自己给自己找的事", t)
            self.assertNotIn("[她今天出门了", t)
        self.assertIn("[她今天校园里的事", t1539)
        self.assertNotIn("[她今天自己给自己找的事", t1539)   # 江滩是傍晚
        self.assertNotIn("[她今天出门了", t1539)
        self.assertIn("[她今天自己给自己找的事", t1900)
        self.assertIn("[她今天出门了", t1900)

    def test_repeat_care(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: "吃了个面包，配的牛奶。"
        try:
            msgs = [{"role": "assistant", "content": "起这么早。吃早饭了没"}]
            out = ts._repeat_care_fix(msgs, "你早上吃东西了吧", "吃了个面包，配的牛奶。你呢，真就空着肚子去上课啊", "p")
            self.assertNotIn("空着肚子", out)
        finally:
            ts._rewrite = old

    def test_wake_claim(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._wake_fix([], "早", "早啊。我九点多起的，刚啃完个面包", datetime.datetime(2026, 12, 16, 7, 40), "p")
            self.assertIn("刚起", out); self.assertNotIn("九点多起", out)
            self.assertEqual(ts._wake_fix([], "早", "早啊。我九点多起的", datetime.datetime(2026, 12, 16, 10, 53), "p"), "")
        finally:
            ts._rewrite = old

    def test_time_feedback(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: "啊，是我记岔了，七点四十就起了"
        try:
            out = ts._clarify_fix([], "七点四十给你发的消息，你画糊涂了", "没糊涂，就是画进去了没看手机", "p")
            self.assertIn("记岔", out)
        finally:
            ts._rewrite = old

    def test_proactive_bad(self):
        self.assertFalse(ts._proactive_ok("手机震才看见你，刚下课"))
        self.assertFalse(ts._proactive_ok("刚看见你消息"))
        self.assertTrue(ts._proactive_ok("陈老师刚走，我把背景压暗了一半"))

    def test_prompt_repeat_care(self):
        p = prompt.build("你早上吃东西了吧", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 10, 59))[0][0]["content"]
        self.assertIn("[别重复关心]", p)
