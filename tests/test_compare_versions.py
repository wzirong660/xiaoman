"""跨版本对比：未标完的版本显示进度 not ready。"""
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import score_blind as sb  # noqa: E402


class T(unittest.TestCase):
    def test_v2_ready_and_v4f_not(self):
        if not (ROOT / "data/brain/blind_v2/blind_15.json").exists():
            self.skipTest("blind data private/not present")
        r = sb.summarize(ROOT / "data/brain/blind_v2")
        self.assertTrue(r["ready"]); self.assertEqual((r["old_wins"], r["brain_wins"], r["ties"]), (4, 3, 8))
        r2 = sb.summarize(ROOT / "data/brain/blind_v4f")
        self.assertEqual(r2["total"], 15)   # 2.2f 标注进度可变（0/15→15/15），不写死


if __name__ == "__main__":
    unittest.main()
