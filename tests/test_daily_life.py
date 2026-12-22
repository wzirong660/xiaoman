"""她自己的每天：生成日终日记、存 life_days、后面几天能查到；不写他、不编没素材的日子。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from scripts import daily_life
from domain import memory, prompt

SID = "qq_life_test"
DAY = "2026-12-15"

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        memory.set_state("day_plan_day", DAY, session_id=SID)
        memory.set_state("day_plan", json.dumps({
            "morning": "上午上油画材料技法课", "afternoon": "下午上素描课",
            "evening": "在画室改静物第三版", "note": "素描课上老师把后半截擦掉重来了",
            "mood": "有点被打击，但静物改出了点样子",
            "events": ["上午九点上油画材料技法课", "下午两点上素描课", "晚上在画室改静物第三版"]}, ensure_ascii=False), session_id=SID)
        memory.set_state("ownlife_days", json.dumps({DAY: "坐公交坐过站了，干脆走回来。"}, ensure_ascii=False), session_id=SID)
        memory.add_message(SID, "assistant", "刚下课，油画材料技法，下午还有素描")
        db = memory._db()
        db.execute("UPDATE messages SET at=? WHERE session_id=?", (datetime.datetime(2026, 12, 15, 9, 43).timestamp(), SID))
        db.commit(); db.close()
        self._old_life = __import__("os").environ.get("XIAOMAN_LIFE_DIR")
        import os
        os.environ["XIAOMAN_LIFE_DIR"] = str(Path(self._tmp.name) / "daily-life")

    def tearDown(self):
        import os
        if self._old_life is None: os.environ.pop("XIAOMAN_LIFE_DIR", None)
        else: os.environ["XIAOMAN_LIFE_DIR"] = self._old_life
        super().tearDown()

    def test_generate_and_inject(self):
        diary = "上午材料技法课听了一堆底料，下午素描被老师擦了半张；晚上还是回画室把静物改了改，心里有点堵，但手没停。"
        with patch.object(daily_life, "chat", return_value=json.dumps({"diary": diary}, ensure_ascii=False)):
            r = daily_life.run(DAY, SID)
        self.assertEqual(r["diary"], diary)
        st = memory.get_state(SID)
        self.assertIn(DAY, json.loads(st["life_days"]))
        self.assertTrue((Path(self._tmp.name) / "daily-life" / f"{DAY}.md").exists())
        p, _ = prompt.build("你这几天都忙什么", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 15, 21, 0))
        t = p[0]["content"]
        self.assertIn("[她这几天的生活", t)
        self.assertIn("材料技法课", t)
        p2, _ = prompt.build("在吗", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 15, 21, 0))
        self.assertNotIn("[她这几天的生活", p2[0]["content"])

    def test_skip_existing(self):
        memory.set_state("life_days", json.dumps({DAY: "已经写过"}, ensure_ascii=False), session_id=SID)
        with patch.object(daily_life, "chat", side_effect=AssertionError("不该再调模型")):
            r = daily_life.run(DAY, SID)
        self.assertEqual(r.get("skipped"), "already")

    def test_no_material(self):
        with patch.object(daily_life, "chat", side_effect=AssertionError("不该调模型")):
            r = daily_life.run("2026-12-01", "qq_empty")
        self.assertIn("error", r)
