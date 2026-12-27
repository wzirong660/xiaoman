"""12-18 试聊发现：图被 half_step/续梦劫持、“有点怪”被当自己情绪、午饭时间对不上、proactive 重复。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
from domain import emotion, memory, prompt
from scripts import dayplan

SID = "qq_today_fix"
NOW = datetime.datetime(2026, 12, 18, 13, 56)

class T(TempDbMixin, unittest.TestCase):
    def test_image_reply_not_hijacked(self):
        with patch.object(ts, "llm_chat", return_value="挺像你"), \
             patch.object(ts, "vision_analyze", return_value={"description": "一只黄白相间的狗翻白眼，配字哎呦我去", "sticker": True}):
            r = ts.reply("看看这个", history=[], trace=False, session_id=SID, direct=True,
                         image="data:image/png;base64,x", image_hint="sticker",
                         now_dt=datetime.datetime(2026, 12, 18, 9, 53))
        self.assertEqual(r["reply"], "挺像你"); self.assertNotIn("梦", r["reply"])
        self.assertEqual(ts._continuation_fix([{"role": "assistant", "content": "昨晚梦见猫"}], "看看这个", "挺像你。我昨晚梦见猫", "p"), "")

    def test_odd_reaction_asks(self):
        old = ts._rewrite; seen = {}
        try:
            def fake(msgs, out, nudge, provider):
                seen["nudge"] = nudge; return "哪儿怪？"
            ts._rewrite = fake
            got = ts._clarify_fix([], "有点怪", "是有点怪，我还没缓过来", "p")
            self.assertEqual(got, "哪儿怪？"); self.assertIn("不是说他自己的情绪", seen["nudge"])
        finally:
            ts._rewrite = old

    def test_emotion_relax_cause_matches_plan(self):
        memory.set_state("day_plan_day", "2026-12-18", session_id=SID)
        memory.set_state("day_plan", json.dumps({
            "morning": "油画静物课，被陈老师挑形体", "afternoon": "风景临摹课，课后取打印作业",
            "evening": "下课回宿舍，躺平追两集剧", "news": "", "note": "下课回宿舍，新画布先不拆，追剧补觉",
            "events": ["上午静物课被陈老师点出罐子透视问题"], "mood": "电量低但底色稳", "self_pick": "今天想歇着，随便刷刷剧"}, ensure_ascii=False), session_id=SID)
        memory.set_state("energy_state", json.dumps({"date": "2026-12-18", "energy": 23}, ensure_ascii=False), session_id=SID)
        em = emotion.current(SID, NOW)
        self.assertTrue(em["relax"])
        self.assertNotIn("江滩", em["cause"]); self.assertNotIn("奶茶", em["cause"])
        self.assertIn("追了会儿剧", em["cause"])

    def test_lunch_in_prompt_and_meal_fix(self):
        memory.set_state("day_plan_day", "2026-12-18", session_id=SID)
        memory.set_state("day_plan", json.dumps({
            "morning": "油画静物课", "lunch": "十二点多在食堂吃的，土豆丝有点酸，吃完就回宿舍了",
            "afternoon": "风景临摹课", "evening": "宿舍追剧", "note": "土豆丝还是酸的"}, ensure_ascii=False), session_id=SID)
        p = prompt.build("今天干嘛了", stage=2, session_id=SID, history=[], now_dt=NOW)[0][0]["content"]
        self.assertIn("午饭", p); self.assertIn("吃完就回宿舍", p)
        self.assertIn("午饭：", dayplan.build_prompt(datetime.date(2026, 12, 18), SID))
        old = ts._rewrite; seen = {}
        try:
            def fake(msgs, out, nudge, provider):
                seen["nudge"] = nudge; return "早吃完了，在宿舍躺了会儿"
            ts._rewrite = fake
            state = memory.get_state(SID)
            got = ts._meal_fix([], "在干嘛呢", "吃饭，下午还有风景临摹课", state, NOW, "p")
            self.assertIn("早吃完", got); self.assertIn("吃完就回宿舍", seen["nudge"])
            got2 = ts._meal_fix([], "快两点了", "在收摊前吃上了，别操心", state, NOW, "p")
            self.assertIn("早吃完", got2)
            # 没有午饭事实就不乱改
            self.assertEqual(ts._meal_fix([], "在干嘛呢", "吃饭", {"day_plan_day": "2026-12-18", "day_plan": "{}"}, NOW, "p"), "")
        finally:
            ts._rewrite = old

    def test_relax_need_follows_actual_source(self):
        memory.set_state("day_plan_day", "2026-12-18", session_id=SID)
        memory.set_state("day_plan", json.dumps({
            "morning": "静物课", "afternoon": "风景临摹", "evening": "回宿舍追剧",
            "self_pick": "今天想歇着，随便刷刷剧", "events": ["老师挑形体"], "mood": "闷"}, ensure_ascii=False), session_id=SID)
        memory.set_state("energy_state", json.dumps({"date": "2026-12-18", "energy": 48}, ensure_ascii=False), session_id=SID)
        em = emotion.current(SID, NOW)
        self.assertIn("追了会儿剧", em["need"])
        self.assertNotIn("江边", em["need"]); self.assertNotIn("奶茶", em["need"])
