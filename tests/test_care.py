import datetime, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.care import maybe_schedule, care_text
from domain.tasks import due_tasks, complete_task

class T(TempDbMixin, unittest.TestCase):
    def test_schedule_and_text(self):
        now=datetime.datetime(2026,12,2,20,0,0)
        t=maybe_schedule("我有点撑不住", "s1", now=now)
        self.assertIsNotNone(t)
        self.assertIn("撑不住", t["quote"])
        self.assertEqual(due_tasks("s1", now=now), [])
        due=due_tasks("s1", now=(now+datetime.timedelta(days=1)).timestamp())
        self.assertEqual(len(due),1); self.assertIn("昨天你说", care_text(due[0]))
        complete_task(due[0]["id"],"s1")
        self.assertEqual(due_tasks("s1"), [])
    def test_no_daily_or_question(self):
        now=datetime.datetime(2026,12,2,20,0,0)
        self.assertIsNone(maybe_schedule("今天好累","s1",now=now))
        self.assertIsNone(maybe_schedule("我是不是撑不住？","s1",now=now))
    def test_severe_skipped(self):
        self.assertEqual(maybe_schedule("我不想活了","s1"), {"skipped":"severe"})
    def test_one_per_day(self):
        now=datetime.datetime(2026,12,2,20,0,0)
        self.assertIsNotNone(maybe_schedule("我有点撑不住","s1",now=now))
        self.assertIsNone(maybe_schedule("我还是很难受","s1",now=now))
if __name__=="__main__": unittest.main()
