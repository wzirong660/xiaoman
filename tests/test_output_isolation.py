"""测试隔离：TempDbMixin 必须把所有生产输出目录/文件重定向到临时目录，不能写 logs/ 或 data/。"""
from __future__ import annotations
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin, ISOLATED_ENV


class T(TempDbMixin, unittest.TestCase):
    def test_all_outputs_isolated(self):
        keys = list(ISOLATED_ENV) + ["XIAOMAN_OUTBOUND_DIR", "XIAOMAN_CASES_DIR"]
        for k in keys:
            v = os.environ.get(k)
            self.assertTrue(v, f"{k} 未隔离")
            self.assertIn(self._tmp.name, v, f"{k} 仍指向生产：{v}")
            self.assertNotIn(str(Path(__file__).resolve().parents[1] / "logs"), v)


if __name__ == "__main__":
    unittest.main()
