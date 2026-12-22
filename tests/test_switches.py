"""回滚开关：成本/遗忘/线程注入可关；outbox 目录可隔离；天气无条件注入。"""
from __future__ import annotations
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory
import infrastructure.llm as llm
from interfaces import qq_adapter as ad


class Switches(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._tmp2 = tempfile.TemporaryDirectory()

    def tearDown(self):
        self._tmp2.cleanup()
        for k in ("XIAOMAN_COST", "XIAOMAN_FORGET", "XIAOMAN_THREADS", "XIAOMAN_OUTBOX_DIR"):
            os.environ.pop(k, None)
        super().tearDown()

    def test_cost_off(self):
        os.environ["XIAOMAN_COST_DIR"] = str(self._tmp2.name)
        os.environ["XIAOMAN_COST"] = "0"
        llm._record("deepseek", "deepseek-flash", {"prompt_tokens": 10, "completion_tokens": 5})
        self.assertEqual(list(Path(self._tmp2.name).glob("*.jsonl")), [])

    def test_forget_off(self):
        now = time.time()
        memory.add_event("很久以前的事", kind="日常", source="他说",
                         at=now - 40 * 86400, session_id="s", expires=0)
        os.environ["XIAOMAN_FORGET"] = "0"
        self.assertIn("很久以前的事", [e["summary"] for e in memory.recent_events(5, session_id="s")])

    def test_threads_off(self):
        memory.open_thread("s", "头像单子还没交")
        from domain.prompt import build
        os.environ["XIAOMAN_THREADS"] = "1"
        on, _ = build("头像单子", session_id="s", history=[])
        os.environ["XIAOMAN_THREADS"] = "0"
        off, _ = build("头像单子", session_id="s", history=[])
        self.assertIn("还没说完", on[0]["content"])
        self.assertNotIn("还没说完", off[0]["content"])

    def test_outbox_env(self):
        os.environ["XIAOMAN_OUTBOX_DIR"] = str(self._tmp2.name)
        ad._outbox("测试消息")
        files = list(Path(self._tmp2.name).glob("*.jsonl"))
        self.assertEqual(len(files), 1)
        self.assertEqual(json.loads(files[0].read_text(encoding="utf-8"))["text"], "测试消息")


class Weather(TempDbMixin, unittest.TestCase):
    def test_weather_always_injected(self):
        from domain.prompt import build
        msgs, _ = build("你那边下没", session_id="wx", history=[], weather="小雨 5–12℃")
        self.assertIn("[天气]", msgs[0]["content"])


if __name__ == "__main__":
    unittest.main()
