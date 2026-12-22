import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.relationship import decide, tick
from domain.memory import get_state, update_state

class T(TempDbMixin, unittest.TestCase):
    def test_stage0_to1(self):
        self.assertEqual(decide(0,.31,.27,2.1,12,.16,.20,0,.12,1,deep=3), 1)
    def test_no_early(self):
        self.assertEqual(decide(0,.31,.27,2.1,12,.10,.10,0,.05), 0)
    def test_deep_required(self):
        # 条数/披露都够，但没聊过几次深的，不升
        self.assertEqual(decide(0,.31,.27,2.1,12,.16,.20,0,.12,1,deep=2), 0)
        self.assertEqual(decide(1,.56,.46,10.1,50,.40,.42,.15,.38,1,deep=7), 1)
    def test_stage1_to2(self):
        self.assertEqual(decide(1,.56,.46,10.1,50,.40,.42,.15,.38,1,deep=8), 2)
    def test_stage2_to3(self):
        self.assertEqual(decide(2,.76,.66,21.1,120,.60,.60,.32,.58,1,deep=15), 3)
    def test_no_downgrade(self):
        self.assertEqual(decide(1,.1,.1,1,1,0,0,0,0), 1)
    def test_boundary_downgrade(self):
        self.assertEqual(decide(2,.9,.9,30,200,1,1,1,1,.2), 1)
        self.assertEqual(decide(3,.9,.9,30,200,1,1,1,1,.1), 2)

    def test_boundary_gate(self):
        self.assertEqual(decide(0,.9,.9,30,200,1,1,1,1,0), 0)
    def test_tick_evidence_depends_on_content(self):
        tick("嗯"); s1 = get_state()
        self.assertEqual(s1["message_count"], "1")
        self.assertEqual(float(s1["disclosure"]), 0.005)
        self.assertEqual(float(s1["responsiveness"]), 0.005)
        self.assertEqual(s1["deep_talks"], "0")
        tick("最近家里出了点事，我有点难受，想找你说说"); s2 = get_state()
        self.assertEqual(s2["message_count"], "2")
        self.assertEqual(float(s2["disclosure"]), 0.035)
        self.assertEqual(s2["deep_talks"], "1")
        self.assertEqual(s2["relationship_stage"], "0")
    def test_tick_manual_freezes_stage_but_keeps_evidence(self):
        update_state({"stage_mode": "manual", "relationship_stage": "2"})
        r = tick("我难受")
        self.assertTrue(r["manual"]); self.assertEqual(r["stage"], 2)
        s = get_state()
        self.assertEqual(s["relationship_stage"], "2")
        self.assertEqual(s["message_count"], "1")
        self.assertEqual(s["deep_talks"], "1")
        self.assertEqual(r["messages"], 1)

    def test_tick_simulated_keeps_evidence(self):
        update_state({"stage_mode": "simulated", "relationship_stage": "1", "message_count": "0"})
        for _ in range(3): tick("今天有点累，想找你说说话")
        s = get_state()
        self.assertEqual(s["message_count"], "3")
        self.assertEqual(s["stage_mode"], "simulated")
        self.assertEqual(s["relationship_stage"], "1")
        self.assertGreater(float(s["disclosure"]), 0.0)
    def test_tick_writes_all_keys(self):
        r = tick("周末一起去看展吧")
        s = get_state()
        for k in ("message_count","deep_talks","familiarity","trust","disclosure","responsiveness","repair","investment","boundary","relationship_stage"):
            self.assertIn(k, s)
        self.assertEqual(r["stage"], int(s["relationship_stage"]))

if __name__ == "__main__": unittest.main()
