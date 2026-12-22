"""canary 观测/数据池：V3 主训练 vs V4 仅评估；不碰真实 DB/日志。"""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import build_rsi_pool as pool
from brain import canary_report as cr


class T(unittest.TestCase):
    def _fixture(self):
        d = Path(tempfile.mkdtemp())
        db = d / "t.db"; log = d / "logs"; log.mkdir()
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, at REAL, meta TEXT, request_id TEXT)")
        rows = [
            ("qq_1", "user", "今天没吃早饭", 1797800000.0, "", "r1"),
            ("qq_1", "assistant", "没吃啊，饿不饿？", 1797800001.0, "", "r1"),
            ("qq_1", "user", "今天看到猫", 1797800100.0, "", "r2"),
            ("qq_1", "assistant", "像年糕啊，我前两天也看到一只橘猫", 1797800101.0, '{"v4_canary": true}', "r2"),
        ]
        c.executemany("INSERT INTO messages (session_id,role,content,at,meta,request_id) VALUES (?,?,?,?,?,?)", rows)
        c.commit(); c.close()
        ev = {"at": "2026-12-21T03:00:00", "session_id": "qq_1", "request_id": "r2", "his": "今天看到猫",
              "v3_reply": "像年糕啊。", "v4_reply": "像年糕啊，我前两天也看到一只橘猫", "sent": True}
        (log / "canary-2026-12-21.jsonl").write_text(json.dumps(ev, ensure_ascii=False) + "\n", encoding="utf-8")
        return db, log

    def test_report_flags_and_consistency(self):
        db, log = self._fixture()
        events = cr.load_events(log); pairs = cr.load_db_pairs(db)
        r = cr.build_report(events, pairs, [])
        self.assertEqual(r["totals"]["sent"], 1)
        p = r["pairs"][0]
        self.assertTrue(p["consistency"]["db_assistant_is_v4"]); self.assertTrue(p["consistency"]["db_has_v4_meta"])
        self.assertIn("fabricated_experience?", p["flags"])
        r2 = cr.build_report([], {}, [{"at": "2026-12-21", "date": "2026-12-21", "note": "今天有点怪"}])
        self.assertEqual(len(r2["feedback"]), 1)

    def test_pool_excludes_v4_from_train(self):
        db, log = self._fixture()
        r = pool.build(db, "qq_1", log_dir=log)
        self.assertEqual(len(r["train"]) + len(r["holdout"]), 1)
        self.assertEqual(r["train"][0]["user"], "今天没吃早饭")
        self.assertEqual(len(r["canary_eval"]), 1)
        self.assertTrue(r["canary_eval"][0]["exclude_from_sft"])
        self.assertEqual(r["canary_eval"][0]["v3"], "像年糕啊。")
        self.assertEqual(r["stats"]["v3_total"], 1)


if __name__ == "__main__":
    unittest.main()
