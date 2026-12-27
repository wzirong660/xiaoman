"""发送侧：主动去重、串行锁存在。"""
from __future__ import annotations
import importlib.util
import unittest
from pathlib import Path
R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("qqs", R / "interfaces/qq_adapter.py")
qq = importlib.util.module_from_spec(spec); spec.loader.exec_module(qq)

class T(unittest.TestCase):
    def test_recent_sent_dict(self):
        self.assertIsInstance(qq._recent_sent, dict)
    def test_send_locks_dict(self):
        self.assertIsInstance(qq._send_locks, dict)

if __name__ == "__main__": unittest.main()
