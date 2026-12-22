import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from infrastructure.bootstrap import configure; configure()
from domain.foundation import knobs, line

class T(TempDbMixin, unittest.TestCase):
    def test_keys(self):
        self.assertEqual(set(knobs()), {"speed","warmth","directness","proactive","detail"})
    def test_care_patience(self):
        from domain.foundation import care, patience
        self.assertTrue(0 <= care() <= 1); self.assertTrue(0 <= patience() <= 1)
    def test_human_line(self):
        from domain.foundation import human_line
        s=human_line(); self.assertIn("细腻",s); self.assertIn("耐心",s)
    def test_needs(self):
        from domain.foundation import needs, motivation
        n=needs(); self.assertTrue(0 <= n["relatedness"] <= 1)
        self.assertTrue(0 <= motivation() <= 1)
    def test_range(self):
        for v in knobs().values(): self.assertGreaterEqual(v,0); self.assertLessEqual(v,1)
    def test_line(self):
        self.assertIn("倾向", line())
if __name__ == "__main__": unittest.main()
