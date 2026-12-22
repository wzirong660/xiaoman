"""成本统计：llm 记录 token → cost.py 汇总。"""
from __future__ import annotations
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("cost_script", R / "scripts/cost.py")
cost = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cost)
import infrastructure.llm as llm


class T(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("XIAOMAN_COST_DIR")
        os.environ["XIAOMAN_COST_DIR"] = self._tmp.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XIAOMAN_COST_DIR", None)
        else:
            os.environ["XIAOMAN_COST_DIR"] = self._old
        self._tmp.cleanup()

    def test_record_and_summary(self):
        llm.set_context("qq_t", "r1")
        llm._record("deepseek", "deepseek-v4-pro", {"prompt_tokens": 1000, "completion_tokens": 100})
        llm._record("deepseek", "deepseek-v4-pro", {"prompt_tokens": 500, "completion_tokens": 50})
        s = cost.summary(1)
        self.assertEqual(s["calls"], 2)
        self.assertEqual(s["tokens_in"], 1500)
        self.assertGreater(s["cost"], 0)
        self.assertEqual(s["by_session"]["qq_t"]["calls"], 2)

    def test_empty(self):
        self.assertEqual(cost.summary(1)["calls"], 0)


if __name__ == "__main__":
    unittest.main()
