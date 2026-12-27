"""评价计数跨适配器重启不清零（否则零星聊天永远攒不到 4 条）。"""
from __future__ import annotations
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("qqa", R / "interfaces/qq_adapter.py")
qq = importlib.util.module_from_spec(spec); spec.loader.exec_module(qq)


class T(unittest.TestCase):
    def test_count_survives_restart(self):
        with tempfile.TemporaryDirectory() as td:
            os.environ["XIAOMAN_RATING_COUNT_FILE"] = str(Path(td) / "count.json")
            os.environ["QQ_RATING_ENABLED"] = "1"      # 默认已关；这里测打开时的计数持久化
            qq._rating["count"] = 0
            asked = [qq._should_ask_rating("嗯，我在呢，刚下课") for _ in range(3)]
            self.assertEqual(asked, [False, False, False])
            # 模拟适配器重启：内存清零，但文件计数应保留
            qq._rating["count"] = 0
            self.assertTrue(qq._should_ask_rating("嗯，我在呢，刚下课"))
            os.environ.pop("XIAOMAN_RATING_COUNT_FILE", None)
            os.environ.pop("QQ_RATING_ENABLED", None)


if __name__ == "__main__":
    unittest.main()
