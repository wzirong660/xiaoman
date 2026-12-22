"""他说晚安后：不再补"我撑不住了"的睡前主动；待发任务被取消。"""
from __future__ import annotations
import datetime, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import initiative, memory
from domain.tasks import add_task, pending_tasks

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.sid="qq_night"
        memory.set_state("relationship_stage","2",session_id=self.sid)
        memory.add_message_pair(self.sid,"在吗","在")
        db=memory._db(); db.execute("UPDATE messages SET at=? WHERE session_id=?", ((datetime.datetime.now()-datetime.timedelta(hours=1)).timestamp(), self.sid)); db.commit(); db.close()

    def test_cancel_pending_bedtime(self):
        add_task(self.sid,"initiative",datetime.datetime.now().timestamp(),
                     {"reason":"bedtime","text":"我撑不住了，先睡啦，晚安。"})
        self.assertEqual(len(pending_tasks(self.sid)),1)
        self.assertGreaterEqual(initiative.cancel_bedtime(self.sid),1)
        self.assertEqual(pending_tasks(self.sid),[])

    def test_plan_skips_when_he_said_goodnight(self):
        memory.add_message_pair(self.sid,"晚安","嗯")
        r=initiative.plan_bedtime(self.sid, now=datetime.datetime(2026,12,11,23,10))
        self.assertEqual(r.get("skipped"),"he_said_goodnight")
