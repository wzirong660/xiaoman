import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.memory import retrieve, stage_now, build, get_state, set_state, update_state, add_his_fact, add_event, recent_events, delete_event, relation_label
from datetime import date

class T(TempDbMixin, unittest.TestCase):
    def test_cat(self): self.assertEqual([x["id"] for x in retrieve("年糕呢")][0], "cat")
    def test_meet(self): self.assertEqual([x["id"] for x in retrieve("我们怎么认识的")][0], "meet")
    def test_stage_gate_teacher(self):
        self.assertEqual(retrieve("陈老师", stage=0), [])
        self.assertTrue(retrieve("陈老师", stage=1))
    def test_his_fact_stage_gate(self):
        fid = add_his_fact("他在成都工作", ["成都"])
        self.assertEqual(retrieve("成都", stage=0), [])
        self.assertEqual([x["id"] for x in retrieve("成都", stage=1)], [fid])
    def test_single_char_triggers_removed(self):
        # “大家”“国家”“买”这类词不应再误召回 home / money
        self.assertEqual([x["id"] for x in retrieve("大家一起去国家博物馆")], [])
        self.assertEqual([x["id"] for x in retrieve("帮我买杯咖啡")], [])
    def test_relation_labels(self):
        self.assertIn("网上", relation_label(0)); self.assertIn("朋友", relation_label(1))
    def test_state_persists_build(self):
        set_state("mood", "测试保留"); build(); self.assertEqual(get_state().get("mood"), "测试保留")
    def test_build_keeps_his_fact(self):
        fid = add_his_fact("他在成都工作", ["成都"])
        build()
        self.assertEqual([x["id"] for x in retrieve("成都", stage=1)], [fid])
    def test_update_state_atomic(self):
        update_state({"mood": "还好", "location": "画室"})
        s = get_state(); self.assertEqual(s["mood"], "还好"); self.assertEqual(s["location"], "画室")
    def test_events(self):
        eid = add_event("__测试事件__", kind="测试", static=False, expires=0)
        self.assertTrue(any(x["id"] == eid for x in recent_events(20)))
        delete_event(eid)
        self.assertFalse(any(x["id"] == eid for x in recent_events(20)))
    def test_events_build_keeps(self):
        eid = add_event("__重建后还在__", kind="测试", static=True)
        build()
        self.assertTrue(any(x["id"] == eid for x in recent_events(20)))
        delete_event(eid)
    def test_stage_now(self):
        s = stage_now(date(2026,11,27)); self.assertEqual(s["age"],21); self.assertEqual(s["grade"],"大三")
        s = stage_now(date(2027,10,1)); self.assertEqual(s["age"],22); self.assertEqual(s["grade"],"大四")
        s = stage_now(date(2028,9,1)); self.assertEqual(s["grade"],"刚毕业")

if __name__ == "__main__": unittest.main()
