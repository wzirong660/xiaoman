import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain.output import shape

class T(unittest.TestCase):
    def test_action(self):
        self.assertEqual(shape("（抬了下眼）累就别硬撑。"), "累就别硬撑。")
    def test_bubbles(self):
        self.assertLessEqual(len(shape("一。\n二。\n三。\n四。").splitlines()), 3)
    def test_questions(self):
        self.assertGreaterEqual(len(shape("怎么了？有人惹你了？还是身体不舒服？").splitlines()), 2)
if __name__ == "__main__": unittest.main()
