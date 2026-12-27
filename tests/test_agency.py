"""主观能动性：她自己看日程/电量/底色/物品/任务/关系，自己决定今天做什么。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import agency, emotion, memory, prompt
from scripts import dayplan

SID = "qq_agency_test"

def _day(d: str) -> datetime.date:
    return datetime.date.fromisoformat(d)

class T(TempDbMixin, unittest.TestCase):
    def _seed_energy(self, prev: str, val: int):
        memory.set_state("energy_state", json.dumps({"date": prev, "energy": val, "boredom": 30}), session_id=SID)

    def test_snapshot_inventory_and_baseline(self):
        self._seed_energy("2026-12-15", 30)
        memory.set_state("life_days", json.dumps({"2026-12-15": "被老师当众擦掉重来，心里堵，食堂又咸，钱也紧。"}, ensure_ascii=False), session_id=SID)
        snap = agency.snapshot(SID, _day("2026-12-16"))
        self.assertTrue(snap["flags"]["canvas_low"]); self.assertTrue(snap["flags"]["money_tight"])
        self.assertEqual(snap["inventory"].get("画布"), "剩最后一张 60×80，下周得买")
        self.assertIn("底色", snap["mood"]["label"])
        self.assertEqual(snap["energy"], "低")   # 12-15 没电记录 → 今天低

    def test_low_energy_rests_and_no_outing(self):
        self._seed_energy("2026-12-15", 30)
        dec = agency.decide(SID, _day("2026-12-16"), now=datetime.datetime(2026, 12, 16, 7, 0))
        self.assertEqual(dec["chosen"]["id"], "rest")
        self.assertFalse(dec["allow_outing"])
        self.assertEqual(dec["self_pick"]["text"], "今天想歇着/随便")
        self.assertIn("不安排出门", " ".join(dec["not_today"]))
        self.assertIn("自己决定", agency.brief(dec))

    def test_outing_when_due_and_able(self):
        memory.set_state("last_outing_day", "2026-12-14", session_id=SID)
        memory.set_state("agency_log", "[]", session_id=SID)
        dec = agency.decide(SID, _day("2026-12-17"), now=datetime.datetime(2026, 12, 17, 7, 0))
        self.assertEqual(dec["chosen"]["id"], "outing")
        self.assertTrue(dec["allow_outing"]); self.assertGreaterEqual(dec["outing_days"], 2)
        self.assertIn("没出门", dec["chosen"]["why"])
        self.assertNotEqual(dec["self_pick"]["text"], "今天想歇着/随便")

    def test_recent_study_gives_way_to_studio(self):
        self._seed_energy("2026-12-16", 70)
        memory.set_state("her_works", json.dumps([{"id": "wk-1", "title": "灰调静物", "stage": "进行中", "updated": "2026-12-16"}], ensure_ascii=False), session_id=SID)
        memory.set_state("her_future", json.dumps({"choice": "还没定", "explored": [{"day": "2026-12-16", "what": "问了学长"}], "next": ["查院校"]}, ensure_ascii=False), session_id=SID)
        memory.set_state("last_outing_day", "2026-12-16", session_id=SID)
        memory.set_state("agency_log", json.dumps([{"date": "2026-12-16", "id": "study", "chosen": "小组PPT"}], ensure_ascii=False), session_id=SID)
        dec = agency.decide(SID, _day("2026-12-17"), now=datetime.datetime(2026, 12, 17, 7, 0))
        self.assertEqual(dec["chosen"]["id"], "studio")
        self.assertIn("画布", dec["chosen"]["label"] + dec["chosen"]["why"] + dec["rationale"])
        self.assertIn("画布只剩最后一张", " ".join(dec["not_today"]))

    def test_deterministic_and_log(self):
        memory.set_state("last_outing_day", "2026-12-14", session_id=SID)
        a = agency.decide(SID, _day("2026-12-17"), now=datetime.datetime(2026, 12, 17, 7, 0))
        b = agency.decide(SID, _day("2026-12-17"), now=datetime.datetime(2026, 12, 17, 7, 0))
        self.assertEqual(a["chosen"]["id"], b["chosen"]["id"]); self.assertEqual(a["chosen"]["score"], b["chosen"]["score"])
        agency.save(SID, a)
        self.assertEqual(agency.load(SID, "2026-12-17")["chosen"]["id"], a["chosen"]["id"])
        log = json.loads(memory.get_state(SID)["agency_log"])
        self.assertEqual(log[-1]["date"], "2026-12-17")

    def test_prompt_injects_agency(self):
        dec = agency.decide(SID, _day("2026-12-16"), now=datetime.datetime(2026, 12, 16, 7, 0))
        agency.save(SID, dec)
        p, _ = prompt.build("你今天怎么安排的", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 18, 0))
        self.assertIn("[她今天自己的决定", p[0]["content"])
        p2, _ = prompt.build("在吗", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 18, 0))
        self.assertNotIn("[她今天自己的决定", p2[0]["content"])

    def test_dayplan_follows_agency_and_blocks_outing_when_low(self):
        self._seed_energy("2026-12-15", 30)
        payload = {"morning": "上课", "afternoon": "上课", "evening": "去江滩", "outing": "去江滩",
                   "note": "", "mood": "", "events": [], "self_pick": "", "campus": "早八点名"}
        sp = dayplan.build_prompt(_day("2026-12-16"), SID)
        self.assertIn("【她自己决定的今天】", sp); self.assertIn("不安排出门", sp)
        with patch("infrastructure.llm.chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = dayplan.run("2026-12-16", SID, force=True)
        self.assertEqual(r["plan"].get("agency", {}).get("chosen"), "rest")
        self.assertEqual(r["plan"].get("outing"), "")
        self.assertIn("歇着", r["plan"].get("self_pick", ""))
        self.assertEqual(agency.load(SID, "2026-12-16")["chosen"]["id"], "rest")

    def test_from_plan_matches_actual(self):
        memory.set_state("day_plan_day", "2026-12-16", session_id=SID)
        memory.set_state("day_plan", json.dumps({"morning": "上课", "afternoon": "小组", "evening": "江滩看日落",
                                                 "outing": "傍晚去江滩", "self_pick": "在江滩坐着", "mood": "松了点",
                                                 "energy": "正常"}, ensure_ascii=False), session_id=SID)
        cur = agency.current(SID, "2026-12-16")
        self.assertEqual(cur.get("source"), "plan"); self.assertEqual(cur["chosen"]["id"], "outing")
        self.assertEqual(cur["self_pick"]["text"], "在江滩坐着")
        p, _ = prompt.build("你今天怎么安排的", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 16, 18, 0))
        self.assertIn("[她今天自己的决定", p[0]["content"]); self.assertIn("江滩", p[0]["content"])

    def test_baseline_low(self):
        memory.set_state("life_days", json.dumps({"2026-12-14": "被老师挑刺，画擦掉重来，食堂咸，钱紧，堵。", "2026-12-15": "熬夜，画歪，被说，累。"}, ensure_ascii=False), session_id=SID)
        b = emotion.baseline(SID, datetime.datetime(2026, 12, 16, 7, 0))
        self.assertEqual(b["label"], "底色偏低")
