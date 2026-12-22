"""大脑 2.2：decision（无 reply）+ 意图 + 带回忆输入 + 防背简历检查。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import decisions as dec  # noqa: E402
from brain import memory_guard as mg  # noqa: E402
from brain import speaker  # noqa: E402


def _decision(**kw):
    d = {
        "weights_used": {"observed": True, "salience": ["他刚那句"], "values_hit": [], "state_mod": {"effort": "低"},
                         "omega_hit": [], "value_conflict": "", "relation": "熟了", "impulse": "", "confidence": 0.7},
        "judgment": {"choice": "reply_short", "choice_label": "短接", "why": "低电，接一句", "expected": "他继续说或停",
                     "identity_check": "像她", "confidence": 0.7},
        "chosen_stance": {"mode": "short", "label": "接一句"},
        "speech_intent": {"say": "接住他这句", "avoid": ["不展开长篇"], "length": "short"},
        "withhold": False,
    }
    d.update(kw)
    return d


class T(unittest.TestCase):
    def test_parse_decision_and_no_reply(self):
        d = dec.parse_decision(json.dumps(_decision()))
        self.assertEqual(d["chosen_stance"]["mode"], "short")
        self.assertNotIn("reply", d)
        with self.assertRaises(ValueError):
            dec.parse_decision(json.dumps(_decision(reply="最终话")))
        with self.assertRaises(ValueError):
            dec.parse_decision(json.dumps(_decision(speech_intent={"say": "x", "avoid": [], "length": "long"})))
        w = _decision(withhold=True)
        w["speech_intent"] = {"say": "", "avoid": ["不说违心话"], "length": "short"}
        w["chosen_stance"] = {"mode": "withhold", "label": "不说"}
        self.assertTrue(dec.parse_decision(json.dumps(w))["withhold"])

    def test_derive_intent(self):
        row = {"judgment": {"choice": "push_back"}, "chosen_stance": {"mode": "push"}, "weights_used": {"value_conflict": "想省力 vs 想顶"}, "withhold": False}
        it = dec.derive_intent(row)
        self.assertIn("顶回去", it["say"]); self.assertTrue(any("不软" in x for x in it["avoid"]))
        self.assertEqual(it["length"], "short")
        row["withhold"] = True
        self.assertEqual(dec.derive_intent(row)["say"], "")

    def test_messages_include_memories_no_reply(self):
        msgs = dec.build_messages({"his": "小学读什么书"}, {"energy": {"energy": 55}}, None,
                                  [{"id": "m-primary-2", "age": "8", "year": "2013", "title": "旧书店买马小跳", "scene": "旧书店", "event": "买了马小跳", "meaning": "爱逛旧书店"}])
        u = json.loads(msgs[1]["content"])
        self.assertEqual(u["life_memories"][0]["title"], "旧书店买马小跳")
        self.assertIn("不要输出 reply", msgs[0]["content"])

    def test_speaker_gets_intent_and_memories(self):
        b = _decision()
        msgs = speaker.build_messages("在吗", [], {}, b,
                                      memories=[{"age": "5", "year": "2010", "title": "年糕来家", "scene": "客厅", "event": "抱回猫", "meaning": "轻手轻脚"}])
        u = json.loads(msgs[1]["content"])
        self.assertEqual(u["brain_decision"]["speech_intent"]["say"], "接住他这句")
        self.assertEqual(u["life_memories"][0]["title"], "年糕来家")

    def test_salvage_truncated(self):
        raw = '{"weights_used": {"observed": true, "salience": ["他"], "values_hit": [], "state_mod": {"effort": "低"}, "confidence": 0.7}, "judgment": {"choice": "reply_short", "why": "接一句"}, "chosen_stance": {"mode": "short", "label": "短接"}, "speech_intent": {"say": "x", "avoid": ["不暴露", "不暴露", "不暴露'
        d = dec.salvage_decision(raw)
        self.assertIsNotNone(d); self.assertEqual(d["chosen_stance"]["mode"], "short"); self.assertTrue(d["speech_intent"]["say"])
        self.assertIsNone(dec.salvage_decision("not json"))

    def test_intent_flat_payload(self):
        from brain import speaker
        flat = {"choice": "reply_short", "choice_label": "短答", "why": "低电，接一句", "chosen_stance": {"mode": "short", "label": "短接"},
                "speech_intent": {"say": "接住他", "avoid": ["不展开"], "length": "short"}, "withhold": False}
        dec = speaker.intent_from_brain(flat)
        self.assertEqual(dec["choice"], "reply_short"); self.assertEqual(dec["chosen_stance"]["mode"], "short")
        self.assertEqual(dec["speech_intent"]["say"], "接住他")

    def test_self_facts_in_speaker_inputs(self):
        from brain import speaker
        b = _decision()
        msgs = speaker.build_messages("你老家在哪？", [], {}, b, memories=[])
        u = json.loads(msgs[1]["content"])
        self.assertIn("宜昌", u["self_facts"]["hometown"]); self.assertEqual(u["self_facts"]["birthday"], "2005-09-12")
        c = speaker.build_messages_compact("你老家在哪？", [], {}, b, memories=[])
        self.assertIn("self_facts", json.loads(c[1]["content"]))
        self.assertIn("self_facts", msgs[0]["content"])  # speaker_v1 提示词规则里有

    def test_compact_mouth_messages(self):
        from brain import speaker
        msgs = speaker.build_messages_compact("年糕最近怎么样", [], {"energy": {"energy": 40}, "emotion": {"label": "累"}}, _decision(),
                                              memories=[{"age": "5", "year": "2010", "title": "年糕来家", "scene": "客厅", "event": "抱回猫", "meaning": "轻手轻脚"}])
        self.assertIn("最终表达模型", msgs[0]["content"])
        u = json.loads(msgs[1]["content"])
        self.assertIn("brain", u); self.assertIn("memories", u); self.assertEqual(u["memories"][0]["title"], "年糕来家")
        self.assertNotIn("weights_used", msgs[1]["content"])

    def test_compact_data_if_present(self):
        p = ROOT / "data/brain/v2/mouth_compact/train.jsonl"
        if not p.exists():
            self.skipTest("mouth_compact data private/not present")
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertGreaterEqual(len(rows), 90)   # 2.2c: life+old+teacher
        r = rows[0]
        self.assertEqual([m["role"] for m in r["messages"]], ["system", "user", "assistant"])
        self.assertIn("最终表达模型", r["messages"][0]["content"])
        self.assertTrue(r["messages"][-1]["content"].strip())

    def test_nomem_contrast(self):
        n = ROOT / "data/brain/v2/life_decisions_nomem.jsonl"
        if not n.exists():
            self.skipTest("contrast data private/not present")
        rows = [json.loads(x) for x in n.read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertEqual(len(rows), 24)
        self.assertTrue(all(r["memories"] == [] for r in rows))
        d = ROOT / "data/brain/v2/decision_contrast"
        counts = {sp: len([1 for x in (d / f"{sp}.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]) for sp in ("train", "valid", "test")}
        self.assertEqual(counts, {"train": 511, "valid": 36, "test": 41})
        # 对照：同一个问题有 with-memory 与 no-memory 两行
        names = [json.loads(x)["messages"][1]["content"] for x in (d / "test.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertTrue(any('"life_memories": []' in c for c in names))

    def test_memory_guard(self):
        self.assertTrue(mg.analyze("嗯，那小心点。")["ok"])
        bad = mg.analyze("我小学读马小跳，初中看草房子，高中集训去画室，大学在武汉宿舍吃食堂，年糕留宜昌。")
        self.assertIn("堆旧事", bad["flags"]); self.assertFalse(bad["ok"])
        self.assertTrue(mg.analyze("我小学读马小跳，初中看草房子，高中集训去画室，大学在武汉宿舍吃食堂。", allow_life=True)["ok"])
        self.assertIn("背简历", mg.analyze("我小学的时候读马小跳，在旧书店买的。")["flags"])

    def test_v2_data_if_present(self):
        p = ROOT / "data/brain/v2/decision/train.jsonl"
        if not p.exists():
            self.skipTest("v2 data private/not present")
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertGreater(len(rows), 400)
        for r in rows[:20]:
            t = json.loads(r["messages"][2]["content"])
            self.assertNotIn("reply", t)
            self.assertIn("speech_intent", t)
            u = json.loads(r["messages"][1]["content"])
            self.assertIn("life_memories", u)
        life = ROOT / "data/brain/v2/life_decisions.jsonl"
        self.assertEqual(len(life.read_text(encoding="utf-8").splitlines()), 24)


if __name__ == "__main__":
    unittest.main()
