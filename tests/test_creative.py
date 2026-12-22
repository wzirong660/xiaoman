"""她的创作档案：真的做了作品才有作品卡/手记/心得；能注入聊天；没做就不编。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from scripts import creative
from domain import memory, prompt
from domain.memory import set_state

SID = "qq_creative_test"
DAY = "2026-12-15"

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        set_state("day_plan_day", DAY, session_id=SID)
        set_state("day_plan", json.dumps({"morning": "上午上油画材料技法课", "afternoon": "下午上素描课",
                                          "evening": "在画室改静物第三版", "note": "把背景压暗了"}, ensure_ascii=False), session_id=SID)
        set_state("life_days", json.dumps({DAY: "晚上在画室把静物第三版背景压暗了，瓶子终于立住。"}, ensure_ascii=False), session_id=SID)
        memory.add_message(SID, "assistant", "晚上在画室改静物，第三版了")
        db = memory._db(); db.execute("UPDATE messages SET at=? WHERE session_id=?", (datetime.datetime(2026, 12, 15, 21, 0).timestamp(), SID)); db.commit(); db.close()
        import os
        self._old = os.environ.get("XIAOMAN_STUDIO_DIR")
        os.environ["XIAOMAN_STUDIO_DIR"] = str(Path(self._tmp.name) / "studio")

    def tearDown(self):
        import os
        if self._old is None: os.environ.pop("XIAOMAN_STUDIO_DIR", None)
        else: os.environ["XIAOMAN_STUDIO_DIR"] = self._old
        super().tearDown()

    def test_work_and_insight_injected(self):
        payload = {"did_work": True, "work": {"work_id": "", "title": "灰调静物·第三版", "medium": "油画", "size": "40×50cm",
                                               "stage": "进行中", "today": "把背景压暗，瓶子的边才立住",
                                               "tried": "用赭石加一点群青压背景", "failed": "干花还是有点糊",
                                               "insight": "以前不敢把背景压这么重，怕闷；其实瓶子要立住，后面就得让。"}}
        with patch.object(creative, "chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = creative.run(DAY, SID)
        self.assertEqual(r["title"], "灰调静物·第三版")
        st = memory.get_state(SID)
        works = json.loads(st["her_works"])
        self.assertEqual(works[0]["insight"], payload["work"]["insight"])
        self.assertTrue((Path(self._tmp.name) / "studio" / f"{DAY}.md").exists())
        p, _ = prompt.build("你最近画了什么，有什么心得", stage=2, session_id=SID, history=[], now_dt=datetime.datetime(2026, 12, 15, 21, 5))
        t = p[0]["content"]
        self.assertIn("[她的作品和创作手记", t)
        self.assertIn("灰调静物·第三版", t)
        self.assertIn("后面就得让", t)

    def test_finish(self):
        payload = {"did_work": True, "work": {"work_id": "", "title": "灰调静物", "medium": "油画", "size": "40×50cm",
                                               "stage": "进行中", "today": "压背景", "tried": "", "failed": "", "insight": "让背景退后"}}
        with patch.object(creative, "chat", return_value=json.dumps(payload, ensure_ascii=False)):
            r = creative.run(DAY, SID)
        res = creative.finish(SID, r["work_id"], "交作业", "2026-12-16")
        self.assertEqual(res["stage"], "交作业")
        ws = json.loads(memory.get_state(SID)["her_works"])
        self.assertEqual(ws[0]["stage"], "交作业"); self.assertEqual(ws[0].get("finished"), "2026-12-16")

    def test_no_work_not_fabricated(self):
        with patch.object(creative, "chat", return_value='{"did_work": false}'):
            r = creative.run(DAY, SID)
        self.assertFalse(r["did_work"])
        self.assertNotIn("her_works", memory.get_state(SID))

    def test_no_material(self):
        with patch.object(creative, "chat", side_effect=AssertionError("不该调模型")):
            r = creative.run("2026-12-01", "qq_none")
        self.assertIn("error", r)
