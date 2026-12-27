"""她的小事落库：今天/昨天能查到，不是临时抽一条。"""
from __future__ import annotations
import datetime, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import turn_service as ts
from domain import memory, prompt

class T(TempDbMixin, unittest.TestCase):
    def test_today_and_past(self):
        sid="qq_ol"
        now=datetime.datetime(2026,12,14,20,0)
        ts._ensure_ownlife("在干嘛", sid, now)
        st=memory.get_state(sid)
        days=json.loads(st.get("ownlife_days") or "{}")
        self.assertIn("2026-12-14", days)
        s,_=prompt.build("在干嘛", stage=2, session_id=sid, now_dt=now)
        self.assertIn("[她今天的一件小事", s[0]["content"])
        memory.set_state("ownlife_days", json.dumps({**days, "2026-12-13":"昨天借了室友的吹风机"}, ensure_ascii=False), session_id=sid)
        s2,_=prompt.build("昨天那个快递呢", stage=2, session_id=sid, now_dt=now)
        self.assertIn("[你之前几天的小事", s2[0]["content"])
