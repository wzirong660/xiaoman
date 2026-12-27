import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain.router import mode

class T(unittest.TestCase):
    def test_emotional(self): self.assertEqual(mode("我难受"), "emotional")
    def test_cause(self): self.assertEqual(mode("老师骂我，我难受"), "daily")
    def test_plan(self): self.assertEqual(mode("周末陪我去江边"), "planning")
    def test_daily(self): self.assertEqual(mode("你在干嘛"), "daily")
    def test_single_char_cause_removed(self):
        # 以前“他/她”是 CAUSE，带这两个字的情绪句都被判成 daily
        self.assertEqual(mode("她骂我 我难受"), "emotional")
        self.assertEqual(mode("他今天没理我，有点烦"), "emotional")
    def test_mafan_is_not_emotion(self): self.assertEqual(mode("麻烦问你个事"), "daily")
if __name__ == "__main__": unittest.main()
