import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.memory import set_state, age_on
from domain.prompt import build

class T(TempDbMixin, unittest.TestCase):
    def test_age_from_state(self):
        set_state("birthday","2006-01-01")
        from datetime import date
        self.assertEqual(age_on(date(2026,1,2)),20)
        self.assertEqual(age_on(date(2026,1,1)),20)
        self.assertEqual(age_on(date(2025,12,31)),19)
    def test_prompt_has_birthday(self):
        msgs,_=build("你哪年出生",stage=1)
        self.assertIn("[生日] 2005-09-12",msgs[0]["content"])
if __name__=="__main__": unittest.main()
