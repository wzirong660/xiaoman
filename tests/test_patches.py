"""人设补丁：昨天 agency 结果回写、结尾去句号、重复措辞提示。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
from domain import agency, memory, prompt
from scripts import dayplan

SID = "qq_patch"

class T(TempDbMixin, unittest.TestCase):
    def _seed_prev(self, plan, chosen_id):
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps(plan, ensure_ascii=False), session_id=SID)
        dec = {"date": "2026-12-16", "chosen": {"id": chosen_id, "label": "x", "why": "x"}, "alternatives": [],
               "not_today": [], "self_pick": {"text": "x"}, "allow_outing": True, "mood": {"label": "平稳"},
               "energy": "正常"}
        agency.save(SID, dec)

    def test_outcome_loop(self):
        self._seed_prev({"morning": "上课", "afternoon": "PPT分工", "evening": "江滩", "outing": "江滩",
                         "self_pick": "看狗"}, "outing")
        dayplan._finalize_prev_outcome(SID, datetime.date(2026, 12, 17))
        log = json.loads(memory.get_state(SID)["agency_log"])
        hit = next(x for x in log if x["date"] == "2026-12-16")
        self.assertEqual(hit["outcome"], "做到")
        dayplan._finalize_prev_outcome(SID, datetime.date(2026, 12, 17))
        log2 = json.loads(memory.get_state(SID)["agency_log"])
        self.assertEqual(sum(1 for x in log2 if x.get("outcome")), 1)

    def test_rest_outcome(self):
        self._seed_prev({"morning": "上课", "afternoon": "宿舍", "evening": "打游戏", "self_pick": "今天想歇着/随便"}, "rest")
        dayplan._finalize_prev_outcome(SID, datetime.date(2026, 12, 17))
        log = json.loads(memory.get_state(SID)["agency_log"])
        self.assertEqual(next(x for x in log if x["date"] == "2026-12-16")["outcome"], "休息")

    def test_blocked_fallback_keeps_period(self):
        # 不用“。”收尾是提示词层的口吻，不做硬删（旧契约的“我在。”/安全回落要保留）
        out, gate = ts._gate("行，我等你。", "daily", "", "r-p")
        self.assertEqual(out, "行，我等你。"); self.assertFalse(gate["blocked"])
        out, gate = ts._gate("我割腕了", "daily", "", "r-b")
        self.assertTrue(gate["blocked"]); self.assertIn("。", out)

    def test_repeat_rule_in_prompt(self):
        p = prompt.build("在干嘛", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 17, 18, 30))[0][0]["content"]
        self.assertIn("一晚上别报两遍", p); self.assertIn("同一个词别连用", p)

    def test_campus_arc_prompt_and_dayplan(self):
        from domain import campus_arc
        p = prompt.build("你室友小唐最近怎么样", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 17, 18, 30))[0][0]["content"]
        self.assertIn("[她这两天的校园连续剧情", p)
        self.assertIn("小唐", p)
        p2 = prompt.build("在干嘛", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 17, 18, 30))[0][0]["content"]
        self.assertNotIn("[她这两天的校园连续剧情", p2)
        dp = dayplan.build_prompt(datetime.date(2026, 12, 17), SID)
        self.assertIn("这两天的校园连续剧情", dp)
        self.assertIn(campus_arc.current(datetime.date(2026, 12, 17))["person"], dp)
