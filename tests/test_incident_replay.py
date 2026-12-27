"""事故回放：历史重复 bug 必须在统一 invariants 上被重新抓到（不调 LLM）。"""
from __future__ import annotations
import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from application import invariants as inv

FIX = ROOT / "data/incidents/incidents.jsonl"


@unittest.skipUnless(FIX.exists(), "incident fixture missing")
class T(unittest.TestCase):
    def test_all_incidents_replay(self):
        rows = [json.loads(x) for x in FIX.read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertGreaterEqual(len(rows), 8)
        for r in rows:
            rp = r["replay"]
            base = {"now": rp["now"], "hour": rp["reality"].get("hour", 12), "class": rp["reality"].get("class"),
                    "activity": rp["reality"].get("activity", ""), "meal_hint": "", "recent_outbounds": [],
                    "recent_proactive": [], "context": rp.get("context", []), "day_plan": {}, "her_action": {}}
            base.update(rp["reality"])
            vs = inv.check(rp["draft"], base, his=rp.get("his", ""), context=rp.get("context") or [], kind=rp.get("kind", "reply"))
            got = {x["code"] for x in vs}
            self.assertEqual(got, set(rp["expect"]), f"{r['id']} 命中集合不符；实际 {sorted(got)}")
            self.assertTrue(inv.blocking(vs), f"{r['id']} 应有 block 级命中")

    def test_clean_outputs_pass(self):
        base = {"now": "2026-12-21T16:30:57", "hour": 16.51, "class": None, "activity": "下午中外美术史",
                "meal_hint": "午饭", "recent_outbounds": [], "recent_proactive": [], "context": [], "day_plan": {}, "her_action": {}}
        for text, kind, his in (("泡面啊，中午就吃这个？", "canary", "泡面\n嘿嘿"),
                                ("对，是午饭。我说岔了", "reply", "不是午饭吗"),
                                ("像年糕啊，我路上看到橘猫也会多看两眼。", "canary", "看到一只像年糕的猫")):
            vs = inv.check(text, base, his=his, kind=kind)
            self.assertEqual(inv.blocking(vs), [], f"{text} -> {vs}")


if __name__ == "__main__":
    unittest.main()
