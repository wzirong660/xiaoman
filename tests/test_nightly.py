"""夜间整理：摘要/事实/梦写库 + 日志。"""
from __future__ import annotations
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory

import importlib.util
R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("nightly_script", R / "scripts/nightly.py")
nightly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nightly)


class T(TempDbMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self._nightly_tmp = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get("XIAOMAN_DB")
        self._old_dir = os.environ.get("XIAOMAN_NIGHTLY_DIR")
        os.environ["XIAOMAN_DB"] = str(memory.DB)
        os.environ["XIAOMAN_NIGHTLY_DIR"] = self._nightly_tmp.name

    def tearDown(self):
        for k, old in (("XIAOMAN_DB", self._old_db), ("XIAOMAN_NIGHTLY_DIR", self._old_dir)):
            if old is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = old
        self._nightly_tmp.cleanup()
        super().tearDown()

    def test_run_writes_log_state_events(self):
        import datetime
        day = datetime.date.today().isoformat()
        memory.add_message_pair("qq_1", "在吗", "在的", request_id="n1")
        memory.add_message_pair("qq_1", "好累", "歇会儿", request_id="n2")
        payload = json.dumps({"summary": "凌晨聊了两句", "dream": "梦见下雨", "facts": [
            {"text": "他今天很累", "evidence": "好累"},
            {"text": "他养了一只猫", "evidence": "对话里没有这句"},
        ]}, ensure_ascii=False)
        with patch("infrastructure.llm.chat", return_value=payload):
            out = nightly.run(day, "qq_1")
        self.assertEqual(out["messages"], 4)
        log = Path(self._nightly_tmp.name) / f"{day}.md"
        self.assertTrue(log.exists())
        self.assertIn("梦见下雨", log.read_text(encoding="utf-8"))
        st = memory.get_state("qq_1")
        self.assertEqual(st.get("last_dream"), "梦见下雨")
        self.assertEqual(st.get("last_dream_day"), day)
        facts = [x["summary"] for x in memory.his_facts("qq_1")]
        self.assertIn("他今天很累", facts)          # 有依据的写回
        self.assertNotIn("他养了一只猫", facts)      # 没依据的丢掉

    def test_rerun_skips(self):
        import datetime
        day = datetime.date.today().isoformat()
        memory.add_message_pair("qq_1", "在吗", "在的", request_id="n3")
        payload = json.dumps({"summary": "一句话", "facts": [], "dream": "梦"}, ensure_ascii=False)
        with patch("infrastructure.llm.chat", return_value=payload):
            nightly.run(day, "qq_1")
            out = nightly.run(day, "qq_1")
        self.assertEqual(out.get("skipped"), "already")

    def test_no_messages_skips(self):
        out = nightly.run("2020-01-01", "qq_1")
        self.assertEqual(out.get("skipped"), "no_messages")


if __name__ == "__main__":
    unittest.main()
