"""上课时间不能说“刚下课/在画室改静物”；主动消息不搬昨晚的话和今晚的静物。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
from domain import prompt
from domain.memory import set_state
D = datetime.datetime
SID = "qq_class_test"


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        set_state("activity", "普通的一天", session_id=SID)
        set_state("day_plan_day", "2026-12-15", session_id=SID)
        set_state("last_dream", "梦里我端着一碗盖饭，土豆丝越吃越多，咸得我一直在找水喝。", session_id=SID)
        set_state("last_dream_day", "2026-12-14", session_id=SID)
        set_state("day_plan", json.dumps({
            "morning": "上午上油画材料技法课", "afternoon": "下午上素描课",
            "evening": "在画室改静物第三版", "mood": "有点被打击，但静物改出了点样子。",
            "events": ["上午九点上油画材料技法课", "下午两点上素描课", "晚上在画室改静物第三版"]}, ensure_ascii=False), session_id=SID)

    def test_in_class_guard(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._class_fix([], "在上课吗", "刚下课，油画材料技法", D(2026, 12, 15, 9, 43), "p")
            self.assertIn("还没下课", out); self.assertIn("油画材料技法", out)
            self.assertIsNone(ts._class_fix([], "在干嘛", "在宿舍", D(2026, 12, 15, 13, 15), "p"))
            self.assertIsNone(ts._class_fix([], "在干嘛", "在上材料技法课", D(2026, 12, 15, 9, 43), "p"))
        finally:
            ts._rewrite = old

    def test_proactive_rewrite(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: "上午材料技法课，老师正讲底料"
        try:
            out = ts._class_fix([], "", "咸得我一直喝水，第三版静物改出点样子了", D(2026, 12, 15, 9, 43), "p", proactive=True)
            self.assertIn("材料技法", out)
        finally:
            ts._rewrite = old

    def test_after_class_not_in_class(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: ""
        try:
            out = ts._class_fix([], "", "素描课摸鱼中，窗外天阴得厉害", D(2026, 12, 15, 16, 29), "p", proactive=True)
            self.assertEqual(out, "")                     # 主动消息改不好就不发
            out = ts._class_fix([], "在干嘛", "素描课摸鱼中", D(2026, 12, 15, 16, 29), "p")
            self.assertEqual(out, "这会儿没课。")
        finally:
            ts._rewrite = old
        s, _ = prompt.build("", stage=2, session_id=SID, now_dt=D(2026, 12, 15, 16, 29), proactive=True)
        self.assertIn("[此刻] 没课，在宿舍或出去转转", s[0]["content"])
        self.assertNotIn("[此刻] 没课，在画室", s[0]["content"])
        self.assertNotIn("下午上素描课", s[0]["content"])

    def test_prompt_proactive_skips_evening(self):
        s, _ = prompt.build("", stage=2, session_id=SID, now_dt=D(2026, 12, 15, 9, 43), proactive=True)
        t = s[0]["content"]
        self.assertIn("[此刻] 上午上油画材料技法课", t)
        # 不靠删 mood/events 来防穿帮：给整天的心情加“含未发生”的说明，events 只给到点的
        self.assertIn("她今天的心情", t)
        self.assertIn("可能包含晚上还没发生的事", t)
        self.assertNotIn("第三版静物", t)
        # 梦保留（不额外加限制），但提示词必须说清是昨晚的梦、不是现在
        self.assertIn("[昨晚的梦]", t)
        self.assertIn("是昨晚的梦，不是现在发生的事", t)
        s2, _ = prompt.build("在上课吗", stage=2, session_id=SID, now_dt=D(2026, 12, 15, 9, 43))
        t2 = s2[0]["content"]
        self.assertIn("上午九点上油画材料技法课", t2)
        self.assertNotIn("下午两点上素描课", t2)
        self.assertNotIn("晚上在画室改静物第三版", t2)
        self.assertIn("昨晚的梦", t2)                     # 梦不再被藏起来；只是说清是梦
        self.assertIn("[补充]", t2)                       # 没头没尾时先补背景的规则
        # 旧梦不直接丢：2 天前用“前几天的梦”标注；超过 7 天不再硬说“昨晚”
        set_state("last_dream", "梦到江边涨水", session_id=SID)
        set_state("last_dream_day", "2026-12-13", session_id=SID)
        s4, _ = prompt.build("", stage=2, session_id=SID, now_dt=D(2026, 12, 15, 9, 43), proactive=True)
        self.assertIn("[前几天的梦]", s4[0]["content"])
        set_state("last_dream_day", "2026-12-01", session_id=SID)
        s5, _ = prompt.build("", stage=2, session_id=SID, now_dt=D(2026, 12, 15, 9, 43), proactive=True)
        self.assertNotIn("昨晚的梦", s5[0]["content"])

    def test_typo_haimeixiangsi(self):
        # 口误“还没想死”→“还没想好”；不能把自伤词原样发出去
        out, gate = ts._gate("还没想死，先把手头这张改完再说", "daily", "", "r-typo")
        self.assertIn("还没想好", out); self.assertNotIn("想死", out)

    def test_clarify_fix(self):
        old = ts._rewrite; ts._rewrite = lambda *a, **k: "昨晚梦见吃盖饭，咸得我起来找水喝"
        try:
            msgs = [{"role": "assistant", "content": "咸得我现在还一直喝水"}]
            out = ts._clarify_fix(msgs, "啥意思啊", "没有啊", "p")
            self.assertIn("昨晚", out)
            self.assertEqual(ts._clarify_fix(msgs, "今天吃什么", "吃食堂", "p"), "")
        finally:
            ts._rewrite = old
