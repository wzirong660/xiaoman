"""表达权重：归一化、情境影响、抽样计数。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import expression

class T(unittest.TestCase):
    def test_sum(self):
        w = expression.effective_weights()
        self.assertAlmostEqual(sum(w.values()), 1.0, places=6)
    def test_context(self):
        a = expression.effective_weights({"his_mood": "难受"})
        b = expression.effective_weights({"his_mood": "开心"})
        self.assertGreater(a["care"], b["care"])
    def test_low_capacity_care_not_top(self):
        w = expression.effective_weights({"stage": 2, "her_energy": 0.2, "night": True, "sensitive": True})
        self.assertLess(w["care"], w["connect"])
        self.assertLess(w["care"], w["busy"])
    def test_disclosure_raises_share(self):
        low = expression.effective_weights({"his_disclosure": 0})
        high = expression.effective_weights({"his_disclosure": 2})
        self.assertGreater(high["share"], low["share"])
    def test_hidden_impulse(self):
        h = expression.new_hidden()
        d = expression.appraise("别烦我，随便你")
        for k in h: h[k] += d[k]
        w0 = expression.effective_weights({})
        w1 = expression.effective_weights({}, hidden=h)
        self.assertGreater(w1["cold"], w0["cold"])
        self.assertLess(w1["care"], w0["care"])
    def test_decay(self):
        h = expression.appraise("喜欢你")
        d = expression.decay(h)
        self.assertLess(abs(d["warmth"]), abs(h["warmth"]))
    def test_sample(self):
        r = expression.sample(n=60, seed=1)
        self.assertEqual(sum(r["counts"].values()), 60)
