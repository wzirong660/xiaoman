"""我作为用户聊出来的两处问题：示例被照抄、异地不许“来找我/来找你”。"""
from __future__ import annotations
import datetime, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import application.turn_service as ts
from _tmpdb import TempDbMixin
from domain import prompt, guard

class T(TempDbMixin, unittest.TestCase):
    def test_example_not_verbatim(self):
        p = prompt.build("在干嘛", stage=2, session_id="qq_rp", history=[], now_dt=datetime.datetime(2026, 12, 17, 12, 0))[0][0]["content"]
        self.assertIn("[情绪的样子", p)
        self.assertNotIn("在想毕业以后干嘛，越想越烦，先不想了", p)
        self.assertIn("脑子里事多，静不下来", p)

    def test_prox_blocks_visit(self):
        for s, want in (("我也想你。别烦了，晚上来找我", "我也想你。别烦了"),
                        ("梦里来找我吧", "梦里来找我吧")):
            out, gate = ts._gate(s, "daily", "", "r-rp")
            self.assertEqual(out, want, s)
            if want == s:
                self.assertFalse(gate["blocked"], s)
            else:
                self.assertEqual(gate["safety"], "")
                self.assertTrue(any("来找" in x for x in guard.prox_hits(s)), s)
        out, gate = ts._gate("等我下课来找你", "daily", "", "r-rp")
        self.assertNotIn("来找", out); self.assertTrue(gate["blocked"])
