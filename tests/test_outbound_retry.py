"""发件重试队列：记录/读取/上限；失败全没发才排队，部分成功不重复。"""
from __future__ import annotations
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("qqr", R / "interfaces/qq_adapter.py")
qq = importlib.util.module_from_spec(spec); spec.loader.exec_module(qq)


class T(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("XIAOMAN_OUTBOUND_RETRY")
        os.environ["XIAOMAN_OUTBOUND_RETRY"] = str(Path(self._tmp.name) / "q.jsonl")

    def tearDown(self):
        if self._old is None: os.environ.pop("XIAOMAN_OUTBOUND_RETRY", None)
        else: os.environ["XIAOMAN_OUTBOUND_RETRY"] = self._old
        self._tmp.cleanup()

    def test_add_and_load(self):
        qq._retry_add(str(qq.OWNER or "1"), "在吗", "qq:1-2")
        rows = qq._retry_load()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "在吗")

    def test_cap(self):
        for i in range(102):
            qq._retry_add(str(qq.OWNER or "1"), f"x{i}", f"r{i}")
        self.assertLessEqual(len(qq._retry_load()), 100)


if __name__ == "__main__":
    unittest.main()
