"""夜间回忆：只读最近对话 → 事件文本；不写 DB。"""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import life_nightly as ln  # noqa: E402


class T(unittest.TestCase):
    def _db(self, rows):
        d = tempfile.mkdtemp()
        p = Path(d) / "t.db"
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, at TEXT)")
        for r in rows:
            c.execute("INSERT INTO messages (session_id, role, content, at) VALUES (?,?,?,?)", r)
        c.commit(); c.close()
        return p

    def test_recent_dialogue_readonly_and_event(self):
        p = self._db([("s", "user", "我今天没吃早饭", "t1"), ("s", "assistant", "没吃啊，那现在饿不饿？", "t2"),
                      ("s", "system", "ignore", "t3")])
        rows = ln.recent_dialogue(p, limit=10)
        self.assertEqual([r["role"] for r in rows], ["user", "assistant"])
        ev = ln.event_text(rows)
        self.assertIn("他：我今天没吃早饭", ev); self.assertIn("小满：没吃啊", ev)

    def test_snapshot_rollback(self):
        import tempfile
        from brain import life_memory as lm
        d = Path(tempfile.mkdtemp()) / "history.json"
        doc = lm.empty_doc(); doc["version"] = "life-v9.0"; doc["memories"] = [{"x": 1}]
        lm.save(doc, d)
        snap = ln.snapshot(d)
        self.assertIsNotNone(snap); self.assertTrue(snap.exists())
        doc2 = lm.load(d); doc2["version"] = "life-v9.1"; lm.save(doc2, d)
        r = ln.rollback_latest(d)
        self.assertTrue(r["ok"]); self.assertEqual(lm.load(d)["version"], "life-v9.0"); self.assertIn("before_rollback", r)
        none = Path(tempfile.mkdtemp()) / "h.json"
        self.assertFalse(ln.rollback_latest(none)["ok"])

    def test_canary_turns_excluded(self):
        d = tempfile.mkdtemp(); p = Path(d) / "t.db"
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, at TEXT, meta TEXT, request_id TEXT)")
        for r in [("s", "user", "今天看到猫", "t1", "", "r1"), ("s", "assistant", "像年糕啊。", "t2", '{"v4_canary": true}', "r1"),
                  ("s", "user", "今天没吃早饭", "t3", "", "r2"), ("s", "assistant", "没吃啊，饿不饿？", "t4", "", "r2")]:
            c.execute("INSERT INTO messages (session_id,role,content,at,meta,request_id) VALUES (?,?,?,?,?,?)", r)
        c.commit(); c.close()
        rows = ln.recent_dialogue(p, limit=10)
        self.assertEqual([r["content"] for r in rows], ["今天没吃早饭", "没吃啊，饿不饿？"])

    def test_incremental_watermark(self):
        p = self._db([("s", "user", "旧消息", "t1"), ("s", "assistant", "旧回", "t2"),
                      ("s", "user", "新消息", "t3"), ("s", "assistant", "新回", "t4")])
        rows, max_seen = ln._scan_dialogue(p, limit=10, after_id=2)
        self.assertEqual([r["content"] for r in rows], ["新消息", "新回"])
        self.assertEqual(max_seen, 4)
        out = Path(tempfile.mkdtemp()) / "history.json"
        ln.save_watermark(out, 9, "v-test"); self.assertEqual(ln.load_watermark(out), 9)

    def test_empty_db(self):
        p = self._db([])
        self.assertEqual(ln.recent_dialogue(p, limit=5), [])


if __name__ == "__main__":
    unittest.main()
