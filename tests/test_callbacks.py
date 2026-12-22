"""关系回调发送侧：care/dev 开关、最近聊过/过期不发；统一在 application.callbacks。"""
from __future__ import annotations
import os, sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from application import callbacks
from domain.tasks import add_task, pending_tasks

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._care=os.environ.get("XIAOMAN_CARE"); self._dev=os.environ.get("XIAOMAN_DEV")
        os.environ.pop("XIAOMAN_CARE",None); os.environ.pop("XIAOMAN_DEV",None)
    def tearDown(self):
        for k,v in (("XIAOMAN_CARE",self._care),("XIAOMAN_DEV",self._dev)):
            if v is None: os.environ.pop(k,None)
            else: os.environ[k]=v
        super().tearDown()
    def test_care_disabled(self):
        os.environ["XIAOMAN_CARE"]="0"
        add_task("s","care",time.time()-1,{"quote":"难受"})
        self.assertEqual(callbacks.collect_due_tasks("s"), [])
        self.assertEqual(pending_tasks("s"), [])
    def test_care_enabled_text(self):
        add_task("s","care",time.time()-1,{"quote":"昨天很难受"})
        out=callbacks.collect_due_tasks("s")
        self.assertEqual(len(out),1); self.assertIn("昨天你说",out[0]["text"])
    def test_initiative_recent_skipped(self):
        from domain.memory import add_message
        add_message("s","user","在吗")
        add_task("s","initiative",time.time()-1,{"text":"刚在画室"})
        self.assertEqual(callbacks.collect_due_tasks("s"), [])
        self.assertEqual(pending_tasks("s"), [])
