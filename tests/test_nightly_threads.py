"""夜间整理要真的把"没说完的事"写成线程（评审 BLOCKER-1 回归）。"""
from __future__ import annotations
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory
import scripts.nightly as nightly


class T(TempDbMixin, unittest.TestCase):
    def test_threads_written(self):
        rows = [{"role": "user", "content": "那个头像单子还没弄完"},
                {"role": "assistant", "content": "慢慢弄，别熬太晚"}]
        payload = json.dumps({"summary": "聊头像单子", "facts": [], "dream": "",
                              "threads": [{"text": "头像单子还没交", "kind": "topic"}]},
                             ensure_ascii=False)
        with patch.object(nightly, "collect", return_value=rows), \
             patch.object(nightly, "chat", lambda *a, **k: payload, create=True), \
             patch("infrastructure.llm.chat", lambda *a, **k: payload):
            r = nightly.run("2026-12-09", "s-night", dry=False, force=True)
        self.assertEqual(r.get("threads"), ["头像单子还没交"])
        got = [x["text"] for x in memory.open_threads("s-night")]
        self.assertIn("头像单子还没交", got)


if __name__ == "__main__":
    unittest.main()
