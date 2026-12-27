"""她自己找事做：想做清单 + 每天 self_pick；不是课/作业/接单；能聊、能搁置。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory, prompt, wants
from scripts import dayplan

SID = "qq_self_test"
DAY = datetime.date(2026, 12, 16)

class T(TempDbMixin, unittest.TestCase):
    def test_seed_has_non_art(self):
        ws = wants.ensure_wants(SID, DAY.isoformat())
        self.assertGreaterEqual(len(ws), 15)
        self.assertTrue(any("游戏" in w["text"] or "剧" in w["text"] for w in ws))
        self.assertTrue(any("年糕" in w["text"] or "外婆" in w["text"] for w in ws))

    def test_prompt_lists_wants_and_self_pick(self):
        wants.ensure_wants(SID, DAY.isoformat())
        p = dayplan.build_prompt(DAY, SID)
        self.assertIn("她自己想做的事", p); self.assertIn("自己给自己找一件", p)
        self.assertIn("学一首新歌", p)

    def test_run_records_self_pick(self):
        wants.ensure_wants(SID, DAY.isoformat())
        payload = {"morning": "上课", "afternoon": "上课", "evening": "宿舍",
                   "note": "买了点橘子", "mood": "还行", "events": [],
                   "outing": "去江滩看日落", "self_pick": "给年糕挑个新猫抓板", "pick_id": ""}
        with patch("infrastructure.llm.chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = dayplan.run(DAY.isoformat(), SID, force=True)
        self.assertEqual(r["plan"]["self_pick"], "给年糕挑个新猫抓板")
        ws = json.loads(memory.get_state(SID)["her_wants"])
        self.assertTrue(any(w["text"] == "给年糕挑个新猫抓板" and w["status"] == "在做" for w in ws))

    def test_fallback_to_existing_want(self):
        wants.ensure_wants(SID, DAY.isoformat())
        payload = {"morning": "上课", "afternoon": "上课", "evening": "宿舍", "note": "", "mood": "", "events": []}
        with patch("infrastructure.llm.chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = dayplan.run(DAY.isoformat(), SID, force=True)
        self.assertTrue(r["plan"].get("self_pick"))
        self.assertTrue(any(w["status"] == "在做" for w in json.loads(memory.get_state(SID)["her_wants"])))

    def test_why_cue_and_rest(self):
        ws = wants.ensure_wants(SID, DAY.isoformat())
        self.assertTrue(any(w.get("why") and w.get("cue") for w in ws))
        # 旧清单缺 why/cue 会被补
        memory.set_state("her_wants", json.dumps([{"id": "w-old", "text": "写一篇随笔，不给人看", "status": "想做", "stage": "想做"}], ensure_ascii=False), session_id=SID)
        ws2 = wants.ensure_wants(SID, DAY.isoformat())
        self.assertTrue(ws2[0].get("why")); self.assertIn("写五行", ws2[0].get("cue", ""))
        # 今天想歇着：不新建 want，不记在做事
        n = len(ws2)
        r = wants.record_pick(SID, DAY.isoformat(), "今天想歇着/随便")
        self.assertEqual(r.get("status"), "歇着")
        self.assertEqual(len(wants.ensure_wants(SID, DAY.isoformat())), n)

    def test_energy_low_allows_rest_fallback(self):
        wants.ensure_wants(SID, DAY.isoformat())
        # 昨晚熬到低电量（<40），今天整体 energy=低；self_pick 可以歇着
        memory.set_state("energy_state", json.dumps({"date": "2026-12-15", "energy": 30, "boredom": 25}, ensure_ascii=False), session_id=SID)
        payload = {"morning": "上课", "afternoon": "上课", "evening": "宿舍", "note": "", "mood": "",
                   "events": [], "energy": "低"}
        with patch("infrastructure.llm.chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = dayplan.run(DAY.isoformat(), SID, force=True)
        self.assertEqual(r["plan"].get("energy"), "低")
        self.assertIn("歇着", r["plan"].get("self_pick", ""))

    def test_prompt_self_questions(self):
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps({"morning": "上课", "afternoon": "上课", "evening": "宿舍",
                                                 "self_pick": "给年糕挑个新猫抓板"}, ensure_ascii=False), session_id=SID)
        wants.ensure_wants(SID, "2026-12-16")
        p, _ = prompt.build("你今天想干嘛", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 21, 0))
        t = p[0]["content"]
        self.assertIn("[她今天自己给自己找的事", t)
        self.assertIn("[她自己想做的事", t)
        p2, _ = prompt.build("在吗", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 21, 0))
        self.assertNotIn("[她自己想做的事", p2[0]["content"])
