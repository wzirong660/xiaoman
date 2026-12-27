"""故事注入：深聊/问过去时一天一条，注入后清掉。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import turn_service as ts
from domain import memory, prompt

class T(TempDbMixin, unittest.TestCase):
    def test_inject_once(self):
        sid="qq_story"; now=datetime.datetime(2026,12,14,20,0)
        memory.set_state("relationship_stage","2",session_id=sid)
        ts._ensure_story("你以前为什么学画", sid, 2, now)
        st=memory.get_state(sid)
        self.assertTrue(st.get("her_story_now"))
        s,_=prompt.build("你以前为什么学画", stage=2, session_id=sid, now_dt=now)
        self.assertIn("[你以前的一件事", s[0]["content"])
        ts._ensure_story("你以前为什么学画", sid, 2, now)
        self.assertEqual(json.loads(memory.get_state(sid)["her_story_now"]).get("text"),
                         json.loads(st["her_story_now"]).get("text"))
