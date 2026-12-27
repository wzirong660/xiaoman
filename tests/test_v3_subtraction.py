"""V3 减法：收尾场景不补自己的事/不追问；不写“先接着你的话”这类元话。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from application import invariants as inv

NOW = "2026-12-23T10:00:00"


def base(**kw):
    d = {"now": NOW, "hour": 10.0, "class": None, "activity": "在宿舍", "meal_hint": "", "recent_outbounds": [],
         "recent_proactive": [], "context": [], "day_plan": {}, "her_action": {}, "degraded": []}
    d.update(kw); return d


class T(unittest.TestCase):
    def test_closing_extra_self_blocked(self):
        vs = inv.check("行，你记。我这会儿在抄马原笔记，手都僵了", base(), his="等下回你我记个笔记", kind="reply")
        self.assertIn("closing", {x["code"] for x in vs})
        self.assertTrue(inv.blocking(vs))

    def test_closing_short_ack_passes(self):
        for t in ("好，你记。", "行，你先忙。", "好。", "行，你忙你的。"):
            vs = inv.check(t, base(), his="等下回你我记个笔记", kind="reply")
            self.assertNotIn("closing", {x["code"] for x in vs}, t)

    def test_meta_phrase_blocked(self):
        vs = inv.check("先接着你的话：怎么累的，上课还是别的事", base(), his="今天好累", kind="reply")
        self.assertIn("meta_phrase", {x["code"] for x in vs})
        self.assertTrue(inv.blocking(vs))


if __name__ == "__main__":
    unittest.main()
