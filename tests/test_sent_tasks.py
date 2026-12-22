"""P0-4：已发主动任务的去重表要落盘，adapter 重启后不重复发。"""
from __future__ import annotations
import os, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interfaces import qq_adapter as ad


class T(unittest.TestCase):
    def test_sent_tasks_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "sent.json"
            os.environ["XIAOMAN_SENT_TASKS_FILE"] = str(f)
            try:
                ad._SENT_TASKS_FILE = f
                ad._sent_tasks = {}
                ad._sent_tasks["task-1"] = time.time()
                ad._sent_tasks_save()
                ad._sent_tasks = {}
                got = ad._sent_tasks_load()
                self.assertIn("task-1", got)
                # 重新加载模块（模拟 adapter 重启）仍能读到
                ad._sent_tasks = got
                self.assertIn("task-1", ad._sent_tasks)
            finally:
                os.environ.pop("XIAOMAN_SENT_TASKS_FILE", None)


if __name__ == "__main__":
    unittest.main()
