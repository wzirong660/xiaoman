"""PII 门不能在空输入时假绿：没有文件 = 没跑 = 退出 1。"""
from __future__ import annotations
import importlib.util, sys, unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]

def load():
    spec = importlib.util.spec_from_file_location("check_pii_mod", R / "scripts/check_pii.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

class T(unittest.TestCase):
    def test_empty_is_not_green(self):
        mod = load()
        old_files = mod.files
        mod.files = lambda staged: []
        old_argv = sys.argv
        sys.argv = ["check_pii.py"]
        try:
            self.assertEqual(mod.main(), 1)
        finally:
            mod.files = old_files; sys.argv = old_argv
    def test_real_files(self):
        mod = load()
        fs = mod.files(False)
        if not fs:
            self.skipTest("不在 git 工作树内，无法验证真实清单")
        self.assertTrue(len(fs) > 0)
