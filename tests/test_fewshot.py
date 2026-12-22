import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain.fewshot import pick, render

class T(unittest.TestCase):
    def test_emotional(self):
        p=pick("emotional","我难受"); self.assertEqual(len(p),2)
    def test_plan(self):
        p=pick("planning","周末去江边"); self.assertTrue(p)
    def test_render(self):
        s=render([("在干嘛","刷手机。")]); self.assertIn("他：在干嘛",s); self.assertIn("她：刷手机",s)
if __name__ == "__main__": unittest.main()
