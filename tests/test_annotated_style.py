import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.fewshot import pick
from domain.style_bank import pick as style_pick

class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._old = os.environ.get("XIAOMAN_FEWSHOT_MODE")
        os.environ["XIAOMAN_FEWSHOT_MODE"] = "hash"   # 内容断言用固定抽取，随机模式由实验覆盖

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_FEWSHOT_MODE", None)
        else:
            os.environ["XIAOMAN_FEWSHOT_MODE"] = self._old
        super().tearDown()

    def test_tired_asks_how(self):
        pairs=pick("emotional","今天好累",1)
        self.assertTrue(any("累" in b or "怎么" in b for a,b in pairs), pairs)
    def test_confused_not_invented(self):
        pairs=style_pick("我俩咋加上的","daily",1)
        self.assertTrue(pairs, pairs)
        self.assertTrue(any("你加的我" in b or "认识" in b for a,b in pairs), pairs)
if __name__=="__main__": unittest.main()
