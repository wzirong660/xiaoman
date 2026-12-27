"""QQ 开发引导：状态/选择/按天完成/验收/日志；不依赖记忆库。"""
from __future__ import annotations
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import dev_guide

class T(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("XIAOMAN_DEV_DIR")
        os.environ["XIAOMAN_DEV_DIR"] = self._tmp.name

    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_DEV_DIR", None)
        else: os.environ["XIAOMAN_DEV_DIR"] = self._old
        self._tmp.cleanup()
    def test_status_and_choose(self):
        r = dev_guide.handle("/dev", issues=[])
        self.assertIn("[开发]", r); self.assertIn("第一阶段", r); self.assertIn("五步", r)
        r2 = dev_guide.handle("/dev 2", issues=[])
        self.assertIn("第 2 步", r2); self.assertIn("记忆", r2)
    def test_rail_days(self):
        r = dev_guide.handle("/dev done", issues=[])
        self.assertIn("1/7", r)
        self.assertNotIn("全部完成", dev_guide.handle("/dev done", issues=[]))
    def test_accept(self):
        self.assertIn("20 个问题全对", dev_guide.handle("/dev accept", issues=[]))
    def test_golden_log(self):
        dev_guide.handle("/dev", issues=[])
        self.assertTrue(list(Path(self._tmp.name).glob("golden/*.jsonl")))
