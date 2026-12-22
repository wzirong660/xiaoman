"""接话守卫：短接话时给重写提示；普通提问不触发。"""
from __future__ import annotations
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from application import turn_service as ts

class T(unittest.TestCase):
    def test_short_backchannel_triggers(self):
        msgs=[{"role":"system","content":"x"},{"role":"assistant","content":"我语气有点冷"},{"role":"user","content":"我说你语气"}]
        old=ts._rewrite
        ts._rewrite=lambda *a, **k: "行，我收着点"
        try:
            self.assertEqual(ts._continuation_fix(msgs,"我说你语气","啊，我以为是天冷","deepseek-pro"),"行，我收着点")
        finally:
            ts._rewrite=old
    def test_pure_ack_does_not_trigger(self):
        msgs=[{"role":"assistant","content":"我困了"},{"role":"user","content":"嗯"}]
        self.assertEqual(ts._continuation_fix(msgs,"嗯","哦，我改","deepseek-pro"),"")
    def test_question_does_not_trigger(self):
        msgs=[{"role":"assistant","content":"我困了"},{"role":"user","content":"你明天几点起？"}]
        self.assertEqual(ts._continuation_fix(msgs,"你明天几点起？","哦，我七点起","deepseek-pro"),"")
