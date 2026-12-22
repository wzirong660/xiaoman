"""入口脚本要能"被直接拉起来"。

看护脚本是 `python interfaces/xxx.py` 这样起的，sys.path[0] 是 interfaces/；
以前 qq_adapter 漏了 sys.path 插入，adapter 一挂，看护每分钟重试都会 ModuleNotFoundError，
QQ 通道就一直起不来。这里用 --help 做最小验证（导入即出错，不会真的起服务）。
"""
from __future__ import annotations
import subprocess
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]


class EntryScripts(unittest.TestCase):
    def _run_help(self, rel: str):
        return subprocess.run([sys.executable, str(R / rel), "--help"],
                              cwd=R, capture_output=True, text=True, timeout=20)

    def test_qq_adapter_runs_standalone(self):
        p = self._run_help("interfaces/qq_adapter.py")
        self.assertEqual(p.returncode, 0, p.stderr[-600:])
        self.assertNotIn("ModuleNotFoundError", p.stderr)

    def test_http_api_runs_standalone(self):
        p = self._run_help("interfaces/http_api.py")
        self.assertEqual(p.returncode, 0, p.stderr[-600:])
        self.assertNotIn("ModuleNotFoundError", p.stderr)
