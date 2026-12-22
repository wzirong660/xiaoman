import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.memory import retrieve

class T(TempDbMixin, unittest.TestCase):
    def test_childhood_on_ask(self):
        self.assertEqual(retrieve("你小时候什么样", stage=0), [])
        ids=[x["id"] for x in retrieve("你小时候什么样", stage=1)]
        self.assertIn("bio-childhood", ids)
        self.assertNotIn("background", ids)
    def test_middle_on_ask(self):
        ids=[x["id"] for x in retrieve("你初中呢", stage=1)]
        self.assertIn("bio-middle", ids)
    def test_not_on_daily(self):
        ids=[x["id"] for x in retrieve("今天好累", stage=0)]
        self.assertFalse(any(x.startswith("bio-") for x in ids))
        self.assertNotIn("background", ids)
    def test_one_bio_max(self):
        ids=[x["id"] for x in retrieve("小时候和初中", stage=0)]
        self.assertLessEqual(sum(1 for x in ids if x.startswith("bio-")),1)
if __name__ == "__main__": unittest.main()
