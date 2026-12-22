"""架构边界：把 ARCHITECTURE.md 第 8 节的规则当测试跑一遍。"""
from __future__ import annotations
import subprocess
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]


class T(unittest.TestCase):
    def test_boundaries(self):
        r = subprocess.run([sys.executable, str(R / "scripts/check_architecture.py")],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
        self.assertIn("OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
