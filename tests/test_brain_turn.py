"""大脑 turn v0：提示词四块、observed=true、withhold 自洽、非法输出拒绝。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import turn as t  # noqa: E402
from brain.weights import load_profile  # noqa: E402

STATE = {
    "day_plan_day": "2026-12-20", "relationship_stage": 2,
    "day_plan": {"morning": "睡到九点", "afternoon": "在宿舍改PPT"},
    "energy": {"energy": 48, "energy_level": "低"},
    "emotion": {"label": "闷，但松了点", "cause": "没睡好"},
    "agency": {"chosen": {"id": "rest", "label": "歇着"}},
    "recent": [{"role": "user", "content": "在吗"}],
}

GOOD = {
    "weights_used": {
        "observed": True,
        "omega_hit": ["不替人决定"],
        "values_hit": [{"value": "日子和钱", "how": "月底紧，不想乱花"}],
        "value_conflict": "想接住他 vs 自己没电",
        "salience": ["他这句‘在吗’", "自己还没缓过来"],
        "relation": "熟了，不用客套",
        "state_mod": {"effort": "低", "explain": "少", "argue": "少", "risk": "低", "initiative": "少"},
        "impulse": "想先躲一会儿",
        "confidence": 0.62,
    },
    "judgment": {"choice": "reply_short", "choice_label": "短回",
                 "why": "没电，先接一句，不展开", "expected": "他别觉得被晾着",
                 "identity_check": "不装没事，也不硬撑", "confidence": 0.6},
    "chosen_stance": {"mode": "short", "label": "短一点，先说在"},
    "reply": "在。怎么了？",
    "withhold": False,
}


class T(unittest.TestCase):
    def test_build_messages_has_blocks_and_profile(self):
        msgs = t.build_messages({"his": "在吗"}, STATE, load_profile())
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])
        self.assertIn("自报权重", msgs[0]["content"])
        u = msgs[1]["content"]
        for tag in ("【原数据 O】", "【真实状态】", "【权重配置 W-v0.1】", "【任务】"):
            self.assertIn(tag, u)
        self.assertIn("在吗", u)
        self.assertIn("value_order", u)
        self.assertIn("只输出一个 JSON", u)

    def test_parse_observed_turn(self):
        out = t.parse_turn("```json\n" + __import__("json").dumps(GOOD, ensure_ascii=False) + "\n```")
        self.assertTrue(out["weights_used"]["observed"])
        self.assertEqual(out["chosen_stance"]["mode"], "short")
        self.assertEqual(out["reply"], "在。怎么了？")
        self.assertAlmostEqual(out["weights_used"]["confidence"], 0.62)

    def test_withhold_must_be_consistent(self):
        w = __import__("json").loads(__import__("json").dumps(GOOD, ensure_ascii=False))
        w["withhold"] = True; w["reply"] = ""; w["chosen_stance"] = {"mode": "withhold", "label": "不说"}
        w["judgment"]["choice"] = "withhold"
        out = t.parse_turn(__import__("json").dumps(w, ensure_ascii=False))
        self.assertTrue(out["withhold"]); self.assertEqual(out["reply"], "")
        w["reply"] = "算了"
        with self.assertRaises(ValueError):
            t.parse_turn(__import__("json").dumps(w, ensure_ascii=False))

    def test_reject_non_observed_or_bad_enum(self):
        w = __import__("json").loads(__import__("json").dumps(GOOD, ensure_ascii=False))
        w["weights_used"]["observed"] = False
        with self.assertRaises(ValueError):
            t.parse_turn(__import__("json").dumps(w, ensure_ascii=False))
        w = __import__("json").loads(__import__("json").dumps(GOOD, ensure_ascii=False))
        w["chosen_stance"]["mode"] = "whatever"
        with self.assertRaises(ValueError):
            t.parse_turn(__import__("json").dumps(w, ensure_ascii=False))
        w = __import__("json").loads(__import__("json").dumps(GOOD, ensure_ascii=False))
        w["judgment"]["choice"] = "eat"
        with self.assertRaises(ValueError):
            t.parse_turn(__import__("json").dumps(w, ensure_ascii=False))

    def test_empty_reply_and_nonempty_salience(self):
        w = __import__("json").loads(__import__("json").dumps(GOOD, ensure_ascii=False))
        w["reply"] = ""
        with self.assertRaises(ValueError):
            t.parse_turn(__import__("json").dumps(w, ensure_ascii=False))
        w = __import__("json").loads(__import__("json").dumps(GOOD, ensure_ascii=False))
        w["weights_used"]["salience"] = []
        with self.assertRaises(ValueError):
            t.parse_turn(__import__("json").dumps(w, ensure_ascii=False))
        with self.assertRaises(ValueError):
            t.validate_observed_weights({"observed": False})


if __name__ == "__main__":
    unittest.main()
