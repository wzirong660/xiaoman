"""短应声/同意：给重写提示；普通句子不触发。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from application import turn_service as ts

class T(unittest.TestCase):
    def test_agreement_triggers(self):
        msgs=[{"role":"assistant","content":"我最近在改一张静物"}]
        old=ts._rewrite; ts._rewrite=lambda *a, **k: "改得还行吧"
        try:
            self.assertEqual(ts._backchannel_fix(msgs,"确实","那也别熬太狠","deepseek-pro"),"改得还行吧")
        finally: ts._rewrite=old
    def test_normal_does_not_trigger(self):
        self.assertEqual(ts._backchannel_fix([], "今天好累","哦，那歇会","deepseek-pro"),"")
