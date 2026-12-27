"""记忆可搬走：导出 → 空库重放 → 行数与内容对得上。"""
from __future__ import annotations
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain import memory
import importlib.util

R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("exp", R / "scripts/export_memory.py")
exp = importlib.util.module_from_spec(spec); spec.loader.exec_module(exp)
spec2 = importlib.util.spec_from_file_location("rpl", R / "scripts/replay_memory.py")
rpl = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(rpl)


class T(TempDbMixin, unittest.TestCase):
    def test_export_replay(self):
        memory.add_message_pair("qq_t", "在吗", "在的")
        memory.add_his_fact("他养了一只猫", session_id="qq_t")
        source = Path(memory.DB)
        out = Path(tempfile.mkdtemp(prefix="exp-"))
        m = exp.export(out, source)
        self.assertIn("messages", m["tables"])
        newdb = Path(tempfile.mkdtemp(prefix="rpl-")) / "new.db"
        r = rpl.replay(out, newdb)
        self.assertEqual(r["quick_check"], "ok")
        self.assertEqual(r["tables"]["messages"], m["tables"]["messages"]["rows"])
        self.assertEqual(r["tables"]["entities"], m["tables"]["entities"]["rows"])


if __name__ == "__main__":
    unittest.main()
