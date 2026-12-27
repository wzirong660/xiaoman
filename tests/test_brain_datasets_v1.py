"""大脑原生 v1：A/B 两视图、observed=true、compact messages、分组切分。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import datasets_v1 as d1  # noqa: E402
from brain.weights import load_profile  # noqa: E402

TURN = {
    "weights_used": {"observed": True, "omega_hit": [], "values_hit": [{"value": "不被冤枉", "how": "他像在说我人不行"}],
                     "value_conflict": "", "salience": ["他这句话"], "relation": "熟了", "state_mod": {"effort": "低"},
                     "impulse": "想顶回去", "confidence": 0.7},
    "judgment": {"choice": "push_back", "choice_label": "顶回去", "why": "碰到硬处", "expected": "他会收一点",
                 "identity_check": "像她", "confidence": 0.7},
    "chosen_stance": {"mode": "push", "label": "不哄，直接顶"},
    "reply": "我画得不好可以，你说我不行——你再说一遍？",
    "withhold": False,
}
STATE = {"day_plan_day": "2026-12-20", "relationship_stage": 2, "energy": {"energy": 48},
         "emotion": {"label": "闷"}, "recent": [{"role": "user", "content": "在吗"}]}


def raw_row(tid, source="counterfactual", kind="cf", **kw):
    r = {"kind": kind, "trajectory_id": tid, "source": source, "O": {"his": "在吗", "context": []},
         "state_snapshot": STATE, "turn": json.loads(json.dumps(TURN, ensure_ascii=False)), "error": ""}
    r.update(kw)
    return r


class T(unittest.TestCase):
    def test_build_two_views(self):
        cf = raw_row("cf-s01-base", counterfactual_group="cf-s01", state_variant="base")
        dlg = raw_row("sim-p01-d0-t1", source="simulated_brain", kind="dialogue", persona="p01", day="2026-12-20", turn_no=1,
                      O={"his": "在吗", "context": [{"role": "user", "content": "在吗"}]})
        a, b = d1.build_v1([cf], [dlg], load_profile())
        self.assertEqual([r["schema"] for r in a], [d1.SCHEMA_A, d1.SCHEMA_A])
        self.assertEqual([r["schema"] for r in b], [d1.SCHEMA_B])
        self.assertEqual(a[1]["trajectory_id"], b[0]["trajectory_id"])
        self.assertTrue(a[0]["weights_used"]["observed"])
        self.assertTrue(b[0]["chosen_stance"]["mode"] == "push")
        d1.validate_v1(a, b)

    def test_non_observed_rejected(self):
        r = raw_row("cf-s01-base", counterfactual_group="cf-s01")
        r["turn"]["weights_used"]["observed"] = False
        with self.assertRaises(ValueError):
            d1.build_v1([r], [], load_profile())

    def test_compact_messages(self):
        a, _ = d1.build_v1([raw_row("cf-s01-base", counterfactual_group="cf-s01")], [], load_profile())
        m = d1.compact_messages(a[0], load_profile())
        self.assertEqual([x["role"] for x in m["messages"]], ["system", "user", "assistant"])
        u = json.loads(m["messages"][1]["content"])
        self.assertIn("weights_profile", u); self.assertIn("O", u)
        t = json.loads(m["messages"][2]["content"])
        self.assertTrue(t["weights_used"]["observed"])
        self.assertIn("chosen_stance", t); self.assertIn("reply", t)

    def test_split_by_group_no_leak(self):
        rows = []
        for i in range(10):
            rows.append(raw_row(f"cf-s{i:02d}-base", counterfactual_group=f"cf-s{i:02d}",
                                O={"his": "在吗", "context": [], "scenario_id": f"s{i:02d}"}))
        a, _ = d1.build_v1(rows, [], load_profile())
        sp = d1.split_rows(a, load_profile())
        self.assertTrue(sp["train"]); self.assertTrue(sp["valid"]); self.assertTrue(sp["test"])
        # 用 user content 里的 scenario_id 检查组不跨集（cf-sXX 唯一）
        sets = {}
        for name, msgs in sp.items():
            ids = set()
            for m in msgs:
                u = json.loads(m["messages"][1]["content"])
                ids.add(str(u["O"].get("scenario_id") or u["O"].get("his")))
            sets[name] = ids
        self.assertFalse(sets["train"] & sets["valid"])
        self.assertFalse(sets["train"] & sets["test"])
        self.assertFalse(sets["valid"] & sets["test"])


if __name__ == "__main__":
    unittest.main()
