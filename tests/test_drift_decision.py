"""--update 必须指向 docs/05 里真实存在的决策，防止无脑更新锚点。"""
from __future__ import annotations
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("drift2", R / "scripts/check_drift.py")
drift = importlib.util.module_from_spec(spec); spec.loader.exec_module(drift)


class T(unittest.TestCase):
    def test_update_requires_existing_decision(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            drift.R = tmp
            drift.ANCHOR = tmp / "anchor.json"
            (tmp / "docs").mkdir()
            (tmp / "docs/05-决策记录.md").write_text("## 2026-12-11 测试决策\n", encoding="utf-8")
            drift.WATCH = ("x",)
            drift.fingerprint = lambda: {"x": "1"}
            sys.argv = ["check_drift.py", "--update", "改了点东西", "--decision", "不存在的决策"]
            self.assertEqual(drift.main(), 2)
            sys.argv = ["check_drift.py", "--update", "改了点东西", "--decision", "测试决策"]
            self.assertEqual(drift.main(), 0)


if __name__ == "__main__":
    unittest.main()
