"""她自己的时间线：说去打饭后过了几小时，不能回"刚吃完"。"""
from __future__ import annotations
import datetime, json, sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import turn_service as ts
from domain import memory, prompt

class T(TempDbMixin, unittest.TestCase):
    def test_prompt_sees_elapsed(self):
        memory.set_state("her_action", json.dumps({"kind":"eat","label":"吃饭","ttl":60,
                         "at":time.time()-3.5*3600}, ensure_ascii=False), session_id="qq_a")
        s,_=prompt.build("在干嘛", stage=2, session_id="qq_a")
        self.assertIn("[你自己的时间线]", s[0]["content"])
        self.assertIn("3.5 小时前", s[0]["content"])
    def test_action_fix(self):
        memory.set_state("her_action", json.dumps({"kind":"eat","label":"吃饭","ttl":60,
                         "at":time.time()-3.5*3600}, ensure_ascii=False), session_id="qq_b")
        msgs=[{"role":"system","content":"x"}]
        old=ts._rewrite; ts._rewrite=lambda *a, **k: "吃完了，后来在画室待了会儿"
        try:
            out=ts._action_fix(msgs,"在干嘛","刚吃完饭","qq_b",datetime.datetime.now(),"deepseek-pro")
            self.assertIn("后来",out)
        finally: ts._rewrite=old
