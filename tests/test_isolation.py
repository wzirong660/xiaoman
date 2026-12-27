import subprocess, sys, unittest
from pathlib import Path
D = Path(__file__).resolve().parents[1]

class T(unittest.TestCase):
    def test_isolation(self):
        r = subprocess.run([sys.executable, str(D/"check_isolation.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

if __name__ == "__main__": unittest.main()
